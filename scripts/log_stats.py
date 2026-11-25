#!/usr/bin/env python3
"""Statistics of each match, computed from its game log (.rcg) and message log (.rcl).

  log_stats.py                    every year with logs -> data/stats/<year>-{teams,agents,events,logs}.csv
  log_stats.py 2005 2023          those years (a year whose files exist is skipped: delete them to redo it)
  log_stats.py --pilot            one game per year, printed, nothing written

Each log is downloaded into memory, parsed once and dropped: no log is ever written to disk. A game gets
statistics only if its log reaches full time and its teams and final score are those of the match row;
`logs.csv` says what happened to every log file. STATS states what each statistic is and how it is computed.
"""
import collections
import concurrent.futures
import csv
import http.client
import math
import re
import statistics
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

import build_pages as bp

OUT = bp.DATA / "stats"
WORKERS = 8  # also the most connections open to the archive at once
SKIP_YEARS = {1999}  # no score in the file names, so the final score of a log cannot be checked

# ---------------------------------------------------------------- what the statistics are

COUNTERS = ("kick", "dash", "turn", "catch", "move", "turn_neck", "change_view", "say", "tackle", "pointto", "attentionto")
BODY = {"kick", "dash", "turn", "catch", "move", "tackle"}  # one per cycle and player
# summed over a side's players to give the team's value
AGENT_SUMS = ("distance", "kicks", "wasted_kicks", "passes", "passes_completed", "shots", "shots_on_target", "tackles", "tackles_won",
              "catches", "dashes", "dashes_tired", "sent", "executed", "messages", "stopped_messages", "active_cycles", "missed",
              "reach_cycles", "missed_in_reach", "extra_body", "view_changes", "neck_changes", "view_cycles", "ball_in_view",
              "says", "say_chars", "attentionto", "pointto", "reaction_cycles", "reactions", "final_stamina")
AGENT = ("match_id", "side", "unum", "type", *AGENT_SUMS, *(f"count_{c}" for c in COUNTERS))  # unum 0 is the coach
TEAM_ONLY = ("goals", "cycles", "play_cycles", "possession", "own_third", "middle_third", "opponent_third", "fouls", "free_kicks",
             "corners", "kick_ins", "goal_kicks", "offsides", "set_pieces", "set_piece_median", "set_piece_worst", "shots_faced",
             "saves", "type_changes", "coach_reaction", "crashes", "players", "senders")
TEAM = ("match_id", "side", *TEAM_ONLY, *AGENT_SUMS)
EVENT = ("match_id", "cycle", "kind", "side", "unum", "detail")
LOG = ("url", "match_id", "format", "status")

# id, label, block, numerator, denominator (None: per game), unit, kind, better, logs needed.
# A match shows numerator/denominator; a team or year shows sum(numerator)/sum(denominator) over its games.
Stat = collections.namedtuple("Stat", "id label block num den unit kind better logs")
STATS = [Stat(*s) for s in (
    ("possession", "Possession", "Play", "possession", "play_cycles", "%", "derived", "high", "rcg"),
    ("opponent_third", "Ball in the opponent's third", "Play", "opponent_third", "play_cycles", "%", "exact", "high", "rcg"),
    ("middle_third", "Ball in the middle third", "Play", "middle_third", "play_cycles", "%", "exact", None, "rcg"),
    ("own_third", "Ball in the own third", "Play", "own_third", "play_cycles", "%", "exact", "low", "rcg"),
    ("passes", "Passes", "Play", "passes", None, "", "derived", None, "rcg"),
    ("pass_completion", "Pass completion", "Play", "passes_completed", "passes", "%", "derived", "high", "rcg"),
    ("shots", "Shots", "Play", "shots", None, "", "derived", "high", "rcg"),
    ("shots_on_target", "Shots on target", "Play", "shots_on_target", None, "", "derived", "high", "rcg"),
    ("wasted_kicks", "Wasted kicks", "Play", "wasted_kicks", "kicks", "%", "exact", "low", "rcg"),
    ("tackles", "Tackles", "Play", "tackles", None, "", "exact", None, "rcg"),
    ("tackle_success", "Tackle success", "Play", "tackles_won", "tackles", "%", "exact", "high", "rcg"),
    ("save_rate", "Save rate", "Play", "saves", "shots_faced", "%", "derived", "high", "rcg"),
    ("catches", "Goalkeeper catches", "Play", "catches", None, "", "exact", None, "rcg"),
    ("fouls", "Fouls", "Referee", "fouls", None, "", "exact", "low", "rcg"),
    ("offsides", "Offsides", "Referee", "offsides", None, "", "exact", "low", "rcg"),
    ("free_kicks", "Free kicks", "Referee", "free_kicks", None, "", "exact", None, "rcg"),
    ("corners", "Corners", "Referee", "corners", None, "", "exact", None, "rcg"),
    ("kick_ins", "Kick-ins", "Referee", "kick_ins", None, "", "exact", None, "rcg"),
    ("goal_kicks", "Goal kicks", "Referee", "goal_kicks", None, "", "exact", None, "rcg"),
    ("set_piece_median", "Set-piece reaction, median", "Speed", "set_piece_median", None, "cycles", "exact", "low", "rcg"),
    ("set_piece_worst", "Set-piece reaction, worst", "Speed", "set_piece_worst", None, "cycles", "exact", "low", "rcg"),
    ("open_play_reaction", "Open-play reaction", "Speed", "reaction_cycles", "reactions", "cycles", "derived", "low", "rcg"),
    ("rejected", "Rejected commands", "Reliability", "rejected", "sent", "%", "exact", "low", "both"),
    ("missed", "Missed cycles in play", "Reliability", "missed", "active_cycles", "%", "exact", "low", "both"),
    ("missed_in_reach", "Missed cycles with the ball in reach", "Reliability", "missed_in_reach", "reach_cycles", "%", "derived", "low", "both"),
    ("extra_body", "Cycles with more than one body command", "Reliability", "extra_body", "active_cycles", "%", "exact", "low", "both"),
    ("crashes", "Crashes or disconnections", "Reliability", "crashes", None, "", "derived", "low", "both"),
    ("distance", "Distance run by the team", "Engineering", "distance", None, "m", "exact", None, "rcg"),
    ("dashes_tired", "Dashes while exhausted", "Engineering", "dashes_tired", "dashes", "%", "exact", "low", "rcg"),
    ("final_stamina", "Stamina left at full time, per player", "Engineering", "final_stamina", "players", "", "exact", None, "rcg"),
    ("ball_in_view", "Ball in view", "Engineering", "ball_in_view", "view_cycles", "%", "derived", "high", "rcg"),
    ("view_changes", "View changes", "Engineering", "view_changes", None, "", "exact", None, "both"),
    ("neck_changes", "Neck turns", "Engineering", "neck_changes", None, "", "exact", None, "both"),
    ("messages", "Messages per cycle", "Engineering", "messages", "cycles", "", "exact", None, "both"),
    ("messages_per_agent", "Messages per agent and cycle", "Engineering", "messages", "agent_cycles", "", "exact", None, "both"),
    ("stoppage_load", "Messages sent while the clock is stopped", "Engineering", "stopped_messages", "messages", "%", "exact", None, "both"),
    ("says", "Says per cycle", "Communication", "says", "cycles", "", "exact", None, "both"),
    ("say_length", "Length of a say", "Communication", "say_chars", "says", "characters", "exact", None, "both"),
    ("attentionto", "Attention changes", "Communication", "attentionto", None, "", "exact", None, "both"),
    ("pointto", "Points", "Communication", "pointto", None, "", "exact", None, "both"),
    ("type_changes", "Player-type changes after kick-off", "Coach", "type_changes", None, "", "exact", None, "rcg"),
    ("coach_reaction", "Coach's reaction after conceding", "Coach", "coach_reaction", None, "cycles", "exact", "low", "both"),
)]
DERIVED_COLUMNS = {"rejected": "sent - executed", "agent_cycles": "cycles * senders"}  # SQL over the team columns
LEADERS = ("pass_completion", "set_piece_median", "open_play_reaction", "tackle_success", "rejected", "missed", "crashes")

# ---------------------------------------------------------------- reading the logs

PLAYMODES = (
    "", "before_kick_off", "time_over", "play_on", "kick_off_l", "kick_off_r", "kick_in_l", "kick_in_r", "free_kick_l", "free_kick_r",
    "corner_kick_l", "corner_kick_r", "goal_kick_l", "goal_kick_r", "goal_l", "goal_r", "drop_ball", "offside_l", "offside_r",
    "penalty_kick_l", "penalty_kick_r", "first_half_over", "pause", "human_judge", "foul_charge_l", "foul_charge_r", "foul_push_l",
    "foul_push_r", "foul_multiple_attack_l", "foul_multiple_attack_r", "foul_ballout_l", "foul_ballout_r", "back_pass_l", "back_pass_r",
    "free_kick_fault_l", "free_kick_fault_r", "catch_fault_l", "catch_fault_r", "indirect_free_kick_l", "indirect_free_kick_r",
    "penalty_setup_l", "penalty_setup_r", "penalty_ready_l", "penalty_ready_r", "penalty_taken_l", "penalty_taken_r", "penalty_miss_l",
    "penalty_miss_r", "penalty_score_l", "penalty_score_r", "illegal_defense_l", "illegal_defense_r")  # rcssserver's types.h
KICK, KICK_FAULT, CATCH, CATCH_FAULT, TACKLE, TACKLE_FAULT, RED = 0x2, 0x4, 0x10, 0x20, 0x1000, 0x2000, 0x80000

# type, flags, x, y, body, neck (degrees), view width, stamina, effort, counters in COUNTERS order; None where the format has none
Player = collections.namedtuple("Player", "type flags x y body neck view stamina effort counts")
NUMBER = r"(-?[\d.]+(?:e[-+]?\d+)?)"
PLAYER = re.compile(
    rf"\(\((l|r) (\d+)\) (-?\d+) (0x[0-9a-f]+) {NUMBER} {NUMBER} \S+ \S+ {NUMBER} {NUMBER}(?: \S+ \S+)? "
    rf"\(v \w {NUMBER}\) (?:\(fp [^)]*\) )?\(s {NUMBER} {NUMBER}[^)]*\) ?(?:\(f [^)]*\) ?)?\(c ([\d ]+)\)\)")
BALL = re.compile(rf"\(show (\d+)(?: \w+ \d+)? \(\(b\) {NUMBER} {NUMBER}")
COMMAND = re.compile(r'\((\w+)([^()"]*(?:"[^"]*"[^()"]*)*)\)')
# a say before 2003 is unquoted and may hold unbalanced parentheses: it ends where the next command or the line does
SAY = re.compile(r'\(say\s*(?:"([^"]*)"\)|(.*?)\)?\s*(?=\((?:%s|ear|eye|bye|done|sense_body|score)\b|$))' % "|".join(COUNTERS))
RECEIVED = re.compile(r"(\d+)(?:,(\d+))?\tRecv (.+)_(\d+|Coach): ?(.*)")


class LogError(Exception):
    """The log cannot be read; str(error) is the status recorded for it."""


def fetch(url):
    """The unpacked log. The archive packs the body again on request, whatever the file's own packing."""
    p = urllib.parse.urlsplit(url)
    req = urllib.request.Request(f"{p.scheme}://{p.netloc}{urllib.parse.quote(p.path)}",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
    for attempt in range(3):
        try:
            data = urllib.request.urlopen(req, timeout=120).read()
            return unpack(data)
        except urllib.error.HTTPError as err:
            if err.code == 404 or attempt == 2:
                raise LogError("unavailable")
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise LogError("unavailable")
        time.sleep(3)


def unpack(data):
    """Gunzip while it is gzip; a truncated archive file gives what can be read."""
    while data[:2] == b"\x1f\x8b":
        d, out = zlib.decompressobj(31), b""
        try:
            out = d.decompress(data)
        except zlib.error:
            raise LogError("unreadable")
        data = out
    return data


def log_format(data):
    if data[:3] == b"ULG":
        return f"ULG{data[3] if data[3] < 32 else chr(data[3])}"
    return "messages" if re.match(rb"\d+(,\d+)?\t", data) else "empty" if not data.strip() else "unknown"


def read_game(data):
    """-> params, types, frames. Each frame is (cycle, playmode, names, score, ball, {(side, unum): Player})."""
    fmt = log_format(data)
    if fmt in ("ULG4", "ULG5", "ULG6"):
        return read_text(data)
    if fmt == "ULG3":
        return read_ulg3(data)
    if fmt == "ULG2":
        return read_ulg2(data)
    raise LogError("empty" if fmt == "empty" else "unreadable")


def read_text(data):
    params, types, frames = {}, {}, []
    mode, names, score = "before_kick_off", ("", ""), (0, 0)
    for line in data.decode("latin-1").splitlines():
        if line.startswith("(show "):
            b = BALL.match(line)
            if not b:
                continue  # the last line of a truncated log
            players = {}
            for side, unum, typ, flags, x, y, body, neck, view, stamina, effort, counts in PLAYER.findall(line):
                c = [int(v) for v in counts.split()]
                players[side, int(unum)] = Player(int(typ), int(flags, 16), float(x), float(y), float(body), float(neck),
                                                  float(view), float(stamina), float(effort), tuple((c + [0] * 11)[:11]))
            frames.append((int(b.group(1)), mode, names, score, (float(b.group(2)), float(b.group(3))), players))
        elif line.startswith("(playmode "):
            mode = line.split()[2].rstrip(")")
        elif line.startswith("(team "):
            f = line.strip("()\n").split()
            names, score = (f[2], f[3]), (int(f[4]), int(f[5]))
        elif line.startswith("(server_param "):
            params = dict(re.findall(r"\((\w+) ([^()]*)\)", line))
        elif line.startswith("(player_type "):
            t = dict(re.findall(r"\((\w+) ([^()]*)\)", line))
            types[int(t["id"])] = float(t["player_size"]) + float(t["kickable_margin"])
    if not frames:
        raise LogError("empty")
    # a goal is written after the frame it happened on: the last score is the final one
    return dict(stamina_max=float(params.get("stamina_max", 8000)), dec_thr=float(params.get("effort_dec_thr", 0.3))), types, frames, names, score


def text16(raw):
    return raw.split(b"\0")[0].decode("latin-1")


def read_ulg3(data):
    types, frames = {}, []
    names, score, mode, cycle = ("", ""), (0, 0), "before_kick_off", 0
    i = 4
    # the parameter records have no length and their size changed over the years: the player types that follow them are found by their spacing
    m = re.search(rb"\x00\x07\x00\x00.{86}\x00\x07\x00\x01", data[:8000], re.S)
    if m:
        i = m.start()
    while i + 2 <= len(data):
        kind, = struct.unpack_from(">h", data, i)
        i += 2
        size = {1: 1428, 5: 1, 6: 36, 7: 88, 2: 4}.get(kind)
        if size is None or i + size > len(data):
            if size is None and not frames:
                raise LogError("unreadable")
            break
        if kind == 1:
            bx, by = struct.unpack_from(">2i", data, i)
            players = {}
            for n in range(22):
                f = struct.unpack_from(">2h7ihxx3i8H", data, i + 16 + 64 * n)
                kick, dash, turn, say, neck, catch, move, view = f[13:21]
                players["lr"[n // 11], n % 11 + 1] = Player(
                    f[1], f[0] & 0xffff, f[2] / 65536, f[3] / 65536, math.degrees(f[6] / 65536), math.degrees(f[7] / 65536),
                    math.degrees(f[8] / 65536), f[10] / 65536, f[11] / 65536, (kick, dash, turn, catch, move, neck, view, say, None, None, None))
            cycle, = struct.unpack_from(">h", data, i + 16 + 64 * 22)
            frames.append((cycle, mode, names, score, (bx / 65536, by / 65536), players))
        elif kind == 2:
            n, = struct.unpack_from(">h", data, i + 2)
            if n < 0:
                raise LogError("unreadable")
            size += n
        elif kind == 5:
            mode = PLAYMODES[data[i]] if data[i] < len(PLAYMODES) else ""
        elif kind == 6:
            ln, ls, rn, rs = struct.unpack_from(">16sh16sh", data, i)
            names, score = (text16(ln), text16(rn)), (ls, rs)
        elif kind == 7:
            f = struct.unpack_from(">hxx14i", data, i)
            types[f[0]] = (f[6] + f[7]) / 65536
        i += size
    if not frames:
        raise LogError("empty")
    return dict(stamina_max=4000.0, dec_thr=0.3), types, frames, names, score


def read_ulg2(data):
    frames, i = [], 4
    names, score = ("", ""), (0, 0)
    while i + 2 <= len(data):
        kind, = struct.unpack_from(">h", data, i)
        i += 2
        if kind == 1 and i + 316 <= len(data) + 2 and i + 314 <= len(data):
            ln, ls, rn, rs = struct.unpack_from(">16sh16sh", data, i + 2)
            names, score = (text16(ln), text16(rn)), (ls, rs)
            pos = struct.unpack_from(">138h", data, i + 38)
            cycle, = struct.unpack_from(">h", data, i + 38 + 276)
            players = {}
            for n in range(1, 23):
                enable, side, unum, _, x, y = pos[6 * n:6 * n + 6]
                if side in (1, -1) and 1 <= unum <= 11:
                    players["l" if side == 1 else "r", unum] = Player(0, enable & 0xffff, x / 16, y / 16, None, None, None, None, None, ())
            mode = PLAYMODES[data[i]] if data[i] < len(PLAYMODES) else ""
            frames.append((cycle, mode, names, score, (pos[4] / 16, pos[5] / 16), players))
            i += 316
        elif kind == 2 and i + 4 <= len(data):
            n, = struct.unpack_from(">h", data, i + 2)
            if n < 0:
                break
            i += 4 + n
        else:
            break
    if not frames:
        raise LogError("unreadable")
    return None, {}, frames, names, score


def read_messages(data):
    """-> {(team, unum): [(cycle, sub-cycle or None, [(command, arguments)])]}; unum 0 is the coach."""
    out = collections.defaultdict(list)
    for line in data.decode("latin-1").splitlines():
        m = RECEIVED.match(line)
        if m:
            cycle, sub, team, unum, text = m.groups()
            says = []
            if "(say" in text:
                text = SAY.sub(lambda s: says.append(("say", s.group(1) or s.group(2) or "")) or "", text)
            out[team, 0 if unum == "Coach" else int(unum)].append(
                (int(cycle), None if sub is None else int(sub), COMMAND.findall(text) + says))
    return out


# ---------------------------------------------------------------- statistics of one game

def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def same_team(log_name, row_name):
    a, b = norm(log_name), norm(row_name)  # binary logs cut the name at 15 characters
    return bool(a) and bool(b) and (a == b or (len(log_name) >= 15 and b.startswith(a)) or bp.key(log_name, True) == bp.key(row_name, True))


def gate(row, frames, names, score):
    """-> {'l': 'left', 'r': 'right'} or the reverse; a LogError says why the log is not this match's."""
    if row["left_score"] == "":
        raise LogError("no_score")
    if same_team(names[0], row["left"]) and same_team(names[1], row["right"]):
        sides = {"l": "left", "r": "right"}
    elif same_team(names[0], row["right"]) and same_team(names[1], row["left"]):
        sides = {"l": "right", "r": "left"}
    else:
        raise LogError("teams_mismatch")
    if (score[0], score[1]) != (int(row[sides["l"] + "_score"]), int(row[sides["r"] + "_score"])):
        raise LogError("score_mismatch")
    if not any(f[1] == "time_over" for f in frames[-400:]) and frames[-1][0] < 5990:
        raise LogError("incomplete")
    return sides


RESTART = re.compile(r"(kick_off|kick_in|free_kick|indirect_free_kick|corner_kick|goal_kick)_([lr])$")
REFEREE = {"free_kick": "free_kicks", "indirect_free_kick": "free_kicks", "corner_kick": "corners", "kick_in": "kick_ins",
           "goal_kick": "goal_kicks", "offside": "offsides", "foul_charge": "fouls", "foul_push": "fouls",
           "foul_multiple_attack": "fouls", "foul_ballout": "fouls"}
GOAL_X, GOAL_Y, THIRD, DECAY, BALL_SIZE = 52.5, 7.01, 17.5, 0.94, 0.085


def is_shot(side, x, y, vx, vy):
    """-> None, 'off' or 'on': would the ball reach the goal line, and between the posts, if nobody touched it?"""
    ahead = GOAL_X - x if side == "l" else GOAL_X + x
    speed = vx if side == "l" else -vx
    if speed <= 0.1 or ahead > GOAL_X or speed * DECAY / (1 - DECAY) < ahead:
        return None
    at = abs(y + vy * ahead / speed)
    return "on" if at <= GOAL_Y else "off" if at <= GOAL_Y + 3 else None


def game_stats(params, types, frames, score):
    """Everything the game log gives: agents {(side, unum): Counter}, teams {side: dict}, events, and what the message log needs."""
    agents = collections.defaultdict(collections.Counter)
    teams = {s: collections.Counter() for s in "lr"}
    pieces = {s: [] for s in "lr"}
    events, conceded = [], {s: [] for s in "lr"}
    rich = params is not None  # ULG2 has no counters, stamina, angles or player types
    reach = {t: r + BALL_SIZE for t, r in types.items()}
    tired = rich and params["dec_thr"] * params["stamina_max"]
    first_type, last_type, last_count, total = {}, {}, {}, collections.defaultdict(lambda: [0] * 11)
    moves, reach_cycles, idle = collections.defaultdict(dict), collections.defaultdict(set), collections.defaultdict(set)
    red, entered, owner, last = set(), {}, None, None
    restart, previous_mode, prev_score = None, None, (0, 0)
    end = 0

    def finish(next_side, goal=None):
        """The last kick of a run has been answered by a touch of next_side (None: play stopped)."""
        nonlocal owner
        if owner is None:
            return
        side, unum, x, y, vx, vy, kicked = owner
        owner = None
        if not kicked:
            return
        a, shot = agents[side, unum], is_shot(side, x, y, vx, vy)
        if goal == side:
            shot = "on"
        if shot and next_side != side:
            a["shots"] += 1
            if shot == "on":
                a["shots_on_target"] += 1
                other = teams["r" if side == "l" else "l"]
                other["shots_faced"] += 1
                other["saves"] += goal != side
        elif next_side or goal is None:
            a["passes"] += 1
            a["passes_completed"] += next_side == side

    def goals(cycle, now):
        """The goals between two scores. The golden goal of 2001 and 2002 ends the game with no goal_l or goal_r mode."""
        nonlocal prev_score
        for n, side in enumerate("lr"):
            for _ in range(now[n] - prev_score[n]):
                prev_score = (prev_score[0] + (side == "l"), prev_score[1] + (side == "r"))
                events.append((cycle, "goal", side, "", prev_score))
                conceded["r" if side == "l" else "l"].append(cycle)
                if owner:
                    finish(None, side)

    for cycle, mode, _, now, (bx, by), players in frames:
        if mode.startswith("penalty_"):
            break  # shoot-out
        if now != prev_score:
            goals(cycle, now)
        new_cycle = last is None or cycle != last[0]
        # --- referee
        if mode != previous_mode:
            if previous_mode == "play_on":
                if mode.startswith(("kick_in", "corner", "goal_kick", "offside")):
                    finish(None)
                owner = None
            m = re.match(r"(.+)_([lr])$", mode)
            if m and m.group(1) in REFEREE:
                teams[m.group(2)][REFEREE[m.group(1)]] += 1
            if mode == "play_on" and restart:
                pieces[restart[0]].append(cycle - restart[1])
            m = RESTART.match(mode)
            restart = (m.group(2), cycle) if m else None
            entered = {}
            previous_mode = mode
        end = cycle
        play = mode == "play_on" and new_cycle
        if play:
            for s, sign in (("l", 1), ("r", -1)):
                t = teams[s]
                t["play_cycles"] += 1
                t["opponent_third" if bx * sign > THIRD else "own_third" if bx * sign < -THIRD else "middle_third"] += 1
            nearest = min(((p.x - bx) ** 2 + (p.y - by) ** 2, k[0]) for k, p in players.items() if p.flags) if any(
                p.flags for p in players.values()) else None
            if nearest:
                teams[nearest[1]]["possession"] += 1
        # --- players
        touches = []
        for k, p in players.items():
            if not p.flags:
                continue  # not connected, or sent off
            a, q = agents[k], last and last[2].get(k)
            if p.flags & RED:
                red.add(k)
            if rich:
                if k not in first_type:
                    first_type[k] = p.type
                if k in last_type and p.type != last_type[k] and cycle > 0:
                    teams[k[0]]["type_changes"] += 1
                    events.append((cycle, "type_change", k[0], k[1], f"{last_type[k]} to {p.type}"))
                last_type[k] = p.type
                c, o = p.counts, last_count.get(k)
                if o is None or c[1] < o[1] or c[2] < o[2]:  # first seen, or reconnected: the counters start again
                    total[k] = [t + (v or 0) for t, v in zip(total[k], c)]
                elif c != o:
                    total[k] = [t + (v or 0) - (w or 0) for t, v, w in zip(total[k], c, o)]
                    if c[1] > o[1]:
                        a["dashes"] += c[1] - o[1]
                        if q and q.stamina is not None and q.stamina < tired:
                            a["dashes_tired"] += c[1] - o[1]
                last_count[k] = c
                a["final_stamina"] = p.stamina
            before = q.flags if q else 0  # actions are read on every frame: a foul's tackle is on the second frame of its cycle
            if p.flags & KICK_FAULT:
                a["kicks"] += 1
                a["wasted_kicks"] += 1
            elif p.flags & KICK:
                a["kicks"] += 1
                touches.append((k, True))
            if p.flags & (TACKLE | TACKLE_FAULT) and not before & (TACKLE | TACKLE_FAULT):
                a["tackles"] += 1
                if not p.flags & TACKLE_FAULT:
                    a["tackles_won"] += 1
                    touches.append((k, True))
            if p.flags & CATCH and not p.flags & CATCH_FAULT and not before & CATCH:
                a["catches"] += 1
                touches.append((k, False))
            if not play:
                continue
            if q and q.flags:
                d = math.hypot(p.x - q.x, p.y - q.y)
                if d <= 2:  # farther is the referee moving the player
                    a["distance"] += d
                    moves[k][cycle] = d
            if p.flags & (TACKLE | TACKLE_FAULT):
                continue  # a tackling player cannot act
            idle[k].add(cycle)
            if rich:
                a["view_cycles"] += 1
                off = (math.degrees(math.atan2(by - p.y, bx - p.x)) - p.body - p.neck + 180) % 360 - 180
                a["ball_in_view"] += abs(off) <= p.view / 2
                r = reach.get(p.type, 1.085)
                near = abs(bx - p.x) <= r and abs(by - p.y) <= r and math.hypot(bx - p.x, by - p.y) <= r
                if near:
                    reach_cycles[k].add(cycle)
                if p.flags & KICK and not p.flags & KICK_FAULT and entered.get(k):
                    a["reaction_cycles"] += cycle - entered[k]
                    a["reactions"] += 1
                    entered[k] = 0  # 0: in reach, already kicked
                if near:
                    entered.setdefault(k, cycle)
                else:
                    entered.pop(k, None)
        # --- touches: who had the ball, and what became of the kick before
        if touches and (mode == "play_on" or RESTART.match(mode)) and last:
            vx, vy = bx - last[1][0], by - last[1][1]
            for k, kicked in touches:
                if owner and owner[:2] != k:
                    finish(k[0])
                owner = (*k, bx, by, vx, vy, kicked)
        last = (cycle, (bx, by), players)
    else:
        goals(end, score)  # written after the last frame
    if rich:
        for k, t in total.items():
            agents[k].update({f"count_{c}": v for c, v, seen in zip(COUNTERS, t, last_count[k]) if seen is not None})
    for s in "lr":
        t = teams[s]
        t["cycles"] = end
        t["goals"] = score[0 if s == "l" else 1]
        t["set_pieces"] = len(pieces[s])
        t["set_piece_median"] = statistics.median(pieces[s]) if pieces[s] else None
        t["set_piece_worst"] = max(pieces[s], default=None)
        t["players"] = sum(1 for k in idle if k[0] == s)
    return agents, teams, events, dict(rich=rich, end=end, idle=idle, reach=reach_cycles, red=red, moves=moves, types=first_type,
                                       conceded=conceded, counted=last_count)


def message_stats(messages, names, agents, teams, events, ctx):
    """Adds what the message log gives, joined to the game log by cycle."""
    side_of = {}
    for team, _ in messages:
        for s, name in zip("lr", names):
            if norm(team) == norm(name) or (len(name) >= 15 and norm(team).startswith(norm(name))):
                side_of[team] = s
    if set(side_of.values()) != {"l", "r"}:
        raise LogError("teams_mismatch")
    coach = {s: [] for s in "lr"}
    for (team, unum), rows in messages.items():
        if team not in side_of:
            continue
        s = side_of[team]
        k, a = (s, unum), agents[s, unum]
        body, sent = collections.Counter(), collections.Counter()
        for cycle, sub, commands in rows:
            if cycle > ctx["end"]:
                break
            a["messages"] += 1
            if sub is not None:
                a["stopped_messages"] += sub > 0
            for name, args in commands:
                sent[name] += 1
                if name == "say":
                    a["say_chars"] += len(args)
                elif name in BODY:
                    body[cycle] += 1
                if unum == 0 and cycle > 0 and name in ("say", "change_player_type"):
                    coach[s].append(cycle)
        a["says"] = sent["say"]
        a["attentionto"], a["pointto"] = sent["attentionto"], sent["pointto"]
        a["view_changes"], a["neck_changes"] = sent["change_view"], sent["turn_neck"]
        if unum == 0 or not rows:
            continue
        counted = [c for c, v in zip(COUNTERS, ctx["counted"].get(k, ())) if v is not None]
        if counted:
            a["sent"] = sum(sent[c] for c in counted)
            a["executed"] = sum(a[f"count_{c}"] for c in counted)
        for cycle in ctx["idle"].get(k, ()):
            a["active_cycles"] += 1
            n = body.get(cycle - 1, 0)  # a command received in one cycle is executed, and shown, in the next
            a["missed"] += n == 0
            a["extra_body"] += n > 1
            if cycle in ctx["reach"].get(k, ()):
                a["reach_cycles"] += 1
                a["missed_in_reach"] += n == 0
        final = max((c for c, _, _ in rows if c <= ctx["end"]), default=0)
        if ctx["end"] - final >= 100 and k not in ctx["red"] and sum(d for c, d in ctx["moves"].get(k, {}).items() if c > final + 20) < 5:
            teams[s]["crashes"] += 1
            events.append((final, "crash", s, unum, "last command"))
    for s in "lr":
        waits = [min(after) - c for c in ctx["conceded"][s] if (after := [x for x in coach[s] if x > c])]
        teams[s]["coach_reaction"] = statistics.median(waits) if waits else None
        teams[s]["crashes"] += 0
        teams[s]["senders"] = len({u for team, u in messages if side_of.get(team) == s})


GAME_AGENT = ("distance", "kicks", "wasted_kicks", "passes", "passes_completed", "shots", "shots_on_target", "tackles", "tackles_won", "catches")
RICH_AGENT = ("dashes", "dashes_tired", "view_cycles", "ball_in_view", "reaction_cycles", "reactions", "final_stamina")
MESSAGE_AGENT = tuple(c for c in AGENT_SUMS if c not in GAME_AGENT + RICH_AGENT)


def fmt(v):
    return "" if v is None else f"{v:.4f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def compute(row, game, messages):
    """One match -> rows for teams, agents and events. game and messages are unpacked logs; messages may be None."""
    params, types, frames, names, score = read_game(game)
    sides = gate(row, frames, names, score)
    agents, teams, events, ctx = game_stats(params, types, frames, score)
    if collections.Counter(e[2] for e in events if e[1] == "goal") != collections.Counter({"l": score[0], "r": score[1]}):
        raise LogError("goals_mismatch")  # the goals seen are not those of the final score: part of the game is missing
    spoken = None
    if messages is not None:
        spoken = read_messages(messages)
        message_stats(spoken, names, agents, teams, events, ctx)
    has_sub = spoken and any(sub is not None for rows in spoken.values() for _, sub, _ in rows)
    has = lambda c: (c in GAME_AGENT or (c in RICH_AGENT and ctx["rich"]) or (  # noqa: E731
        c in MESSAGE_AGENT and spoken and (c != "stopped_messages" or has_sub) and (ctx["rich"] or c not in ("sent", "executed", "reach_cycles", "missed_in_reach"))))
    mid, agent_rows, team_rows = row["match_id"], [], []
    for (s, unum), a in sorted(agents.items()):
        r = dict(match_id=mid, side=sides[s], unum=unum, type=ctx["types"].get((s, unum)))
        r.update({c: a[c] for c in AGENT_SUMS if has(c) and (unum or c in MESSAGE_AGENT)})
        r.update({f"count_{c}": a[f"count_{c}"] for c in COUNTERS if f"count_{c}" in a})
        agent_rows.append(r)
    for s in "lr":
        r = {c: teams[s][c] for c in TEAM_ONLY}
        for c in AGENT_SUMS:
            r[c] = sum(a.get(c, 0) for (t, _), a in agents.items() if t == s) if has(c) else None
        if not spoken:
            r["crashes"] = r["coach_reaction"] = r["senders"] = None
        if not ctx["rich"]:
            r["type_changes"] = None
        if log_format(game) not in ("ULG5", "ULG6"):
            r["fouls"] = None  # the server calls fouls since 2010
        team_rows.append(dict(r, match_id=mid, side=sides[s]))
    event_rows = []
    for cycle, kind, s, unum, detail in sorted(events, key=lambda e: (e[0], e[1])):
        if kind == "goal":  # the score in the order of the match row
            detail = "-".join(map(str, detail if sides["l"] == "left" else detail[::-1]))
        event_rows.append(dict(match_id=mid, cycle=cycle, kind=kind, side=sides[s], unum=unum, detail=detail))
    return team_rows, agent_rows, event_rows


def one(task):
    """Worker: fetch a match's logs, compute, drop them."""
    row, logs = task
    if any(part != "full" for _, part, _ in logs):
        return [], [], [], [(u, row["match_id"], "", "partial") for _, _, u in logs]
    data, formats, status = {}, {}, {}
    for _, _, url in logs:
        try:
            raw = fetch(url)
            formats[url] = log_format(raw)
            status[url] = "empty" if formats[url] == "empty" else "unused"
            data[url] = raw
        except LogError as err:
            formats[url], status[url] = "", str(err)
    game = next((u for u in data if formats[u].startswith("ULG")), None)  # by content: the .rcl files of 2000 are game logs
    talk = next((u for u in data if formats[u] == "messages"), None)
    result = [], [], []
    if game:
        try:
            try:
                result = compute(row, data[game], data.get(talk))
                status.update({u: "ok" for u in (game, talk) if u})
            except LogError as err:
                if not talk or str(err) != "teams_mismatch":
                    raise
                result = compute(row, data[game], None)  # the game log is right, the message log is not
                status[game], status[talk] = "ok", "teams_mismatch"
        except LogError as err:
            status[game] = str(err)
        except Exception as err:  # one odd log must not lose its year: it is printed, and counted in logs.csv
            print(f"  {row['match_id']}: {type(err).__name__}: {err}", file=sys.stderr)
            status[game] = "unreadable"
    return (*result, [(u, row["match_id"], formats[u], status[u]) for _, _, u in logs])


def tasks(year):
    with open(bp.DATA / "match_logs.csv") as fh:
        logs = collections.defaultdict(list)
        for r in csv.DictReader(fh):
            logs[r["match_id"]].append((r["kind"], r["part"], r["url"]))
    return [(r, logs[r["match_id"]]) for r in bp.load_matches(year) if logs.get(r["match_id"])]


def write(year, results):
    OUT.mkdir(exist_ok=True)
    teams, agents, events, logs = ([r for res in results for r in res[n]] for n in range(4))
    for name, fields, rows in (("teams", TEAM, teams), ("agents", AGENT, agents), ("events", EVENT, events),
                               ("logs", LOG, [dict(zip(LOG, r)) for r in logs])):  # logs last: they mark the year as done
        with open(OUT / f"{year}-{name}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fields, lineterminator="\n")
            w.writeheader()
            w.writerows({k: fmt(r.get(k)) for k in fields} for r in rows)
    count = collections.Counter(r[3] for r in logs)
    print(f"{year}: {len(teams) // 2} games of {len(results)}; logs: {', '.join(f'{k} {v}' for k, v in count.most_common())}", flush=True)


# ---------------------------------------------------------------- checks, run by build_pages.py check

def selfcheck():
    """One tiny game written in each format: l7 passes to l9, l9 shoots and scores."""
    ball = {1: 0.0, **{c: 3.0 * (c - 1) for c in range(2, 19)}, 19: 53.0, 6000: 0.0}
    spot = lambda s, u: {("l", 7): (0, 0), ("l", 9): (11, 0)}.get((s, u), (-30 if s == "l" else 40, 2 * u))  # noqa: E731
    text, v3, v2 = ["ULG5", "(server_param (stamina_max 8000)(effort_dec_thr 0.3))",
                    "(player_type (id 0)(player_size 0.3)(kickable_margin 0.7))"], b"ULG\x03", b"ULG\x02"
    v3 += b"".join(struct.pack(">hhxx14i", 7, t, *[0] * 4, 0, 19661, 45875, *[0] * 7) + b"\0" * 28 for t in range(2))
    for c, x in ball.items():
        mode = "time_over" if c == 6000 else "goal_l" if c == 19 else "play_on"
        score = int(c >= 19)
        flags = {(s, u): 3 if (c, s, u) in ((2, "l", 7), (5, "l", 9)) else 1 for s in "lr" for u in range(1, 12)}
        kicks = {("l", 7): int(c >= 2), ("l", 9): int(c >= 5)}
        text += [f"(playmode {c} {mode})", f"(team {c} Alpha Beta {score} 0)",
                 f"(show {c} ((b) {x} 0 0 0) " + " ".join(
                     f"(({s} {u}) 0 {hex(f)} {spot(s, u)[0]} {spot(s, u)[1]} 0 0 0 0 (v h 90) (s 8000 1 1 1) (c {kicks.get((s, u), 0)} 0 0 0 0 0 0 0 0 0 0))"
                     for (s, u), f in flags.items()) + ")"]
        team = struct.pack(">16sh16sh", b"Alpha", score, b"Beta", 0)
        pm = bytes([PLAYMODES.index(mode)])
        v3 += b"\0\5" + pm + b"\0\6" + team + b"\0\1" + struct.pack(">4i", int(x * 65536), 0, 0, 0)
        for (s, u), f in flags.items():
            px, py = spot(s, u)
            v3 += struct.pack(">2h7ihxx3i8H", f, 0, px * 65536, py * 65536, 0, 0, 0, 0, 102944, 1, 4000 * 65536, 65536, 65536, kicks.get((s, u), 0), *[0] * 7)
        v3 += struct.pack(">hxx", c)
        v2 += b"\0\1" + pm + b"\0" + team + struct.pack(">6h", 1, 0, 0, 0, int(x * 16), 0)
        for (s, u), f in flags.items():
            px, py = spot(s, u)
            v2 += struct.pack(">6h", f, 1 if s == "l" else -1, u, 0, px * 16, py * 16)
        v2 += struct.pack(">h", c)
    talk = "".join(f'{c},0\tRecv {t}_{u}: ({"kick 50 0" if (c, t, u) in ((1, "Alpha", 7), (4, "Alpha", 9)) else "turn 0"})(say "a(b")\n'
                   for c in range(1, 18) for t in ("Alpha", "Beta") for u in range(1, 12)).encode()
    row = dict(match_id="x", left="Alpha2005", left_score="1", right="Beta", right_score="0")
    for game in ("\n".join(text).encode(), v3, v2):
        label = log_format(game)
        (left, right), agents, events = compute(row, game, talk)
        got = {a["unum"]: a for a in agents if a["side"] == "left"}
        assert (left["passes"], left["passes_completed"], left["shots"], left["shots_on_target"]) == (1, 1, 1, 1), label
        assert (got[7]["passes_completed"], got[9]["shots_on_target"], right["shots_faced"], right["saves"]) == (1, 1, 1, 0), label
        assert [(e["cycle"], e["kind"], e["detail"]) for e in events if e["kind"] == "goal"] == [(19, "goal", "1-0")], label
        assert left["missed"] == 11 and left["says"] == 17 * 11, (label, left["missed"], left["says"])  # only cycle 1 follows no message
        assert left["play_cycles"] == 18 and left["possession"] + right["possession"] == 18, label
        swapped = dict(row, left="Beta", left_score="0", right="Alpha", right_score="1")
        assert compute(swapped, game, None)[2][0]["detail"] == "0-1", label
        for wrong, why in ((dict(row, left_score="2"), "score_mismatch"), (dict(row, left="Gamma"), "teams_mismatch"), (dict(row, left_score=""), "no_score")):
            try:
                compute(wrong, game, None)
                raise AssertionError(f"{label}: {why} not found")
            except LogError as err:
                assert str(err) == why, (label, err)
    assert SAY.sub("", "(say (2 b  (2 t) (turn 5)") == "(turn 5)"


def check_data(score_of, logs):
    """Rules of data/stats; returns the problems. score_of: match_id -> (left, right) goals; logs: the rows of match_logs.csv."""
    problems, owner = [], {r["url"]: r["match_id"] for r in logs}
    kinds = {r["url"]: r["kind"] for r in logs}
    for year in sorted({int(i.split("-")[0]) for i in owner.values()} - SKIP_YEARS):
        if not (OUT / f"{year}-logs.csv").exists():
            problems.append(f"stats: {year} has logs and no statistics")
            continue
        rows = {}
        for name in ("teams", "agents", "events", "logs"):
            with open(OUT / f"{year}-{name}.csv") as fh:
                rows[name] = list(csv.DictReader(fh))
        seen = collections.Counter(r["url"] for r in rows["logs"])
        mine = {u for u, i in owner.items() if i.startswith(f"{year}-")}
        problems += [f"stats {year}: log {u} listed {seen[u]} times" for u in mine | set(seen) if seen[u] != 1 or u not in mine]
        problems += [f"stats {year}: {r['url']} belongs to {owner.get(r['url'])}, not {r['match_id']}" for r in rows["logs"]
                     if owner.get(r["url"]) != r["match_id"]]
        problems += [f"stats {year}: {r['url']} is {r['format']}, match_logs.csv says {kinds.get(r['url'])}" for r in rows["logs"]
                     if r["format"].startswith("ULG") and kinds.get(r["url"]) != "rcg"]
        good = {r["match_id"] for r in rows["logs"] if r["status"] == "ok" and r["format"].startswith("ULG")}
        sides = collections.Counter(r["match_id"] for r in rows["teams"])
        problems += [f"stats {year}: {i} has {sides[i]} team rows" for i in good | set(sides) if sides[i] != (2 if i in good else 0)]
        problems += [f"stats {year}: {i} has statistics and no log that passed" for i in
                     {r["match_id"] for n in ("agents", "events") for r in rows[n]} - good]
        sums = collections.defaultdict(collections.Counter)
        for r in rows["agents"]:
            for c in AGENT_SUMS:
                sums[r["match_id"], r["side"]][c] += float(r[c] or 0)
        goals = collections.Counter((r["match_id"], r["side"]) for r in rows["events"] if r["kind"] == "goal")
        for r in rows["teams"]:
            k = r["match_id"], r["side"]
            if float(r["goals"]) != score_of.get(r["match_id"], {}).get(r["side"]) or goals[k] != int(r["goals"]):
                problems.append(f"stats {year}: {k} goals {r['goals']} differ from the match or its events")
            problems += [f"stats {year}: {k} {c} {r[c]} is not its players' {sums[k][c]}" for c in AGENT_SUMS
                         if r[c] and abs(float(r[c]) - sums[k][c]) > 0.01]
            if sum(int(r[c]) for c in ("own_third", "middle_third", "opponent_third")) != int(r["play_cycles"]):
                problems.append(f"stats {year}: {k} thirds do not add up")
            problems += [f"stats {year}: {k} {s.id} {r[s.num]} of {r[s.den]}" for s in STATS if s.unit == "%" and s.num in r
                         and r[s.num] and r[s.den] and float(r[s.num]) > float(r[s.den])]
    return problems


def main(argv):
    years = [int(a) for a in argv if a.isdigit()] or [y for y in range(1997, 2027) if y not in SKIP_YEARS]
    with concurrent.futures.ProcessPoolExecutor(WORKERS) as pool:
        if "--pilot" in argv:
            picks = [ts[len(ts) // 2] for y in years if (bp.DATA / "matches" / f"{y}.csv").exists() and (ts := tasks(y))]
            for (row, _), res in zip(picks, pool.map(one, picks)):
                print(row["match_id"], row["left"], row["left_score"], row["right_score"], row["right"], [r[2:] for r in res[3]],
                      [{k: fmt(t.get(k)) for k in ("goals", "possession", "passes", "passes_completed", "shots_on_target", "missed")} for t in res[0]])
            return
        for year in years:
            if (OUT / f"{year}-logs.csv").exists() or not (bp.DATA / "matches" / f"{year}.csv").exists():
                continue
            ts = tasks(year)
            if ts:
                write(year, list(pool.map(one, ts, chunksize=1)))


if __name__ == "__main__":
    main(sys.argv[1:])
