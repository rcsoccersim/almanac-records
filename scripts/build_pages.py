#!/usr/bin/env python3
"""Turn the saved archive listings into per-year match CSVs and Markdown result pages.

  build_pages.py parse            data/listings + data/raw  -> data/matches/<year>.csv
  build_pages.py render           data/matches + data/*.csv -> results/<year>-...md
  build_pages.py check            self-check against the official podium list

Years listed in MANUAL have hand-entered CSVs (no scores in the archive file names) and are
never overwritten by `parse`.
"""
import collections
import csv
import itertools
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HOST = "https://archive.robocup.info"
FIELDS = ["match_id", "stage", "group", "when", "left", "left_score", "right", "right_score",
          "left_pen", "right_pen", "evidence_url", "evidence_kind"]
KINDS = {"log", "board", "table"}  # evidence_kind values; a log row's files are in data/match_logs.csv
MANUAL = {1999}

# <Left>_<goals>[_<penalties>]-vs-<Right>_<goals>[_<penalties>]
SIDES = re.compile(r"^(.+?)_(\d{1,2})(?:_(\d{1,2}))?-vs-(.+?)_(\d{1,2})(?:_(\d{1,2}))?$")
SKIP_DIR = re.compile(r"coach|eval|/OZ/|logs-raw|AIRG|-broken|/Tests/|Challenge|Friendly|illegal", re.I)


def row(stage, group, when, m, path):
    left, ls, lp, right, rs, rp = m.groups()
    if (lp is None) != (rp is None):  # "Ri-one_2006_3": the number belongs to the name
        return None
    return dict(stage=stage, group=group, when=when, left=left, left_score=ls, right=right,
                right_score=rs, left_pen=lp or "", right_pen=rp or "", evidence_url=HOST + path)


def split_dir(parts):
    """['MainRound', 'GroupK'] -> ('MainRound', 'GroupK')."""
    return (parts[0] if parts else "", "/".join(parts[1:]))


def parse_listing(year, tree):
    """Files named <timestamp>-<sides>.rcg.gz; 2001 has a date-time pair, 2000 its own form."""
    rows, seen = [], {}
    for path in (DATA / "listings" / f"{tree}-{year}.txt").read_text().splitlines():
        rel = path.split(f"/RoboCup/{year}/", 1)[1]
        if SKIP_DIR.search("/" + rel) or not re.search(r"\.(rcg|rcl)(\.gz)?$", rel):
            continue
        *dirs, name = rel.split("/")
        stem = re.sub(r"\.(rcg|rcl)(\.gz)?$", "", name)
        if year == 2000:  # FCPortugal-1_vs_Brainstormers_2K-0_2000Sep03-045001
            m0 = re.match(r"^(.+)-(\d+)_vs_(.+)-(\d+)_(2000\w{3}\d\d-\d{6})$", stem)
            if not m0:
                continue
            when, sides = m0.group(5), f"{m0.group(1)}_{m0.group(2)}-vs-{m0.group(3)}_{m0.group(4)}"
        else:
            m0 = re.match(r"^(\d{8}-\d{6}|\d{12,14})-(.+)$", stem)
            if not m0:
                continue
            when, sides = m0.groups()
        m = SIDES.match(sides)
        if not m or "null" in (m.group(1), m.group(4)) or re.match(r"test\d|head$|tail$", m.group(1)):
            continue
        if year == 2001:
            dirs = dirs[1:]  # drop "logs/"
        if year == 2002:  # only server/date folders exist: the day is the only structure
            stage, group = f"2002-06-{dirs[1][2:]}", ""
        else:
            stage, group = split_dir(dirs)
            if year in (2000, 2001):
                stage, group = ("Group stage", stage) if stage.lower().startswith("group") else (stage, "")
        key = (when, sides) if year == 2002 else (stage, group, when, sides)  # 2002: one game, two server folders
        kind = "rcg" if year == 2000 else re.search(r"\.(rcg|rcl)", name).group(1)  # the .rcl files of 2000 are game logs (data/stats)
        log = (kind, "full", HOST + path)
        if key in seen:  # .rcg and .rcl of the same game
            if seen[key]:
                seen[key]["logs"].append(log)
            continue
        r = seen[key] = row(stage, group, when, m, path.rsplit("/", 1)[0] + "/")
        if r:
            r.update(evidence_kind="log", logs=[log])
            rows.append(r)
    return sorted(rows, key=lambda r: (r["when"]))


def parse_1998():
    """data/raw/1998-TABLE.txt: one line per half (suffix -1/-2, -3 = extra time, -0 = whole game)."""
    games = collections.OrderedDict()
    for line in (DATA / "raw" / "1998-TABLE.txt").read_text().splitlines():
        f = line.split()
        if len(f) != 9:
            continue
        mid, part = f[0].rsplit("-", 1)
        ls, rs, left, right = int(f[5]), int(f[6]), f[7], f[8]
        g = games.setdefault(mid, dict(when=f"1998-07-{int(f[2]):02d} {f[3]}", left=left, right=right, l=0, r=0))
        if left == g["left"]:
            g["l"] += ls; g["r"] += rs
        else:  # teams swap sides at half time
            g["l"] += rs; g["r"] += ls
    url = HOST + "/TODO/Soccer/Simulation/2D/logs/RoboCup/1998/logs/"
    rows = []
    for mid, g in games.items():
        stage, group = ("Round stage", "Group " + mid[1]) if mid[0] == "1" else ("Knockout stage", mid[1:])
        rows.append(dict(stage=stage, group=group, when=g["when"], left=g["left"], left_score=g["l"],
                         right=g["right"], right_score=g["r"], left_pen="", right_pen="", evidence_url=url, evidence_kind="table"))
    return rows


SCORE = r"\(?\d+(?:\+\d+)?\)?\s?-\s?\(?\d+(?:\+\d+)?\)?"
BOARDS = {  # year -> (text file, evidence URL, {group letter: stage})
    1997: ("manual/1997-board.txt",
           "https://web.archive.org/web/19980516033317/http://ci.etl.go.jp/~noda/soccer/RoboCup97/result.sim.html",
           dict.fromkeys("ABCDEFGH", "Round stage"), "Knockout stage"),
    2024: ("raw/rcss-2024-board.txt", "https://rcsoccersim.github.io/pdfs/information-board-2024.pdf",
           dict(zip("ABCDEFGHIJKL", ["Seeding round"] * 2 + ["First round"] * 2 + ["Second round"] * 2
                    + ["Third round"] * 2 + ["Main round (first leg)"] * 2 + ["Main round (second leg)"] * 2)),
           "Final round (step ladder)"),
    2026: ("raw/rcss-2026-board.txt", "https://rcsoccersim.github.io/pdfs/information-board-2026.pdf",
           dict(zip("ABCDEFGHIJKLMNOPQRST", ["Seeding round"] * 4 + ["First round"] * 4 + ["Second round"] * 4
                    + ["Third round"] * 4 + ["Main round (first leg)"] * 2 + ["Main round (second leg)"] * 2)),
           "Final round (step ladder)"),
}
BOARDS[2025] = ("raw/rcss-2025-board.txt", "https://rcsoccersim.github.io/pdfs/information-board-2025.pdf",
                BOARDS[2024][2], BOARDS[2024][3])


def split_score(text):
    """'1 - 1 (2 - 3)' -> (1, 1, 2, 3); '(4+2) - (4+0)' -> (4, 4, 2, 0); '2-0' -> (2, 0, '', '')."""
    m = re.match(r"\(?(\d+)(?:\+(\d+))?\)?\s?-\s?\(?(\d+)(?:\+(\d+))?\)?(?:\s*\(\s*(\d+)\s*-\s*(\d+)\s*\))?", text)
    ls, lx, rs, rx, lp, rp = m.groups()
    if lx is not None:
        lp, rp = lx, rx
    return ls, rs, lp or "", rp or ""


def parse_board(year):
    """Cross tables ('Group X' header, one row per team) and the final ladder of an information board."""
    fname, url, stages, ladder_stage = BOARDS[year]
    lines = [l for l in (DATA / fname).read_text().splitlines() if l.strip() and not l.startswith("#")]
    groups, order, cur, ladder, in_ladder = {}, [], None, [], False
    for i, line in enumerate(lines):
        head = re.match(r"\s*Group ([A-Z])\s", line)
        scores = re.findall(SCORE, line)
        if re.search(r"Defender\s+(M|score)\s+Challenger", line):
            cur, in_ladder = None, True
        elif in_ladder:
            m = re.match(r"\s*(\S+(?: \S+)*?)\s{2,}(.+?)\s{2,}(%s(?:\s*\(\s*\d+\s*-\s*\d+\s*\))?)\s{2,}(.+?)\s*$" % SCORE, line)
            if m:
                ladder.append(m.groups())
            else:
                in_ladder = False
        elif head and "," not in line:
            cur = head.group(1)
            if cur not in groups:
                groups[cur] = []
                order.append(cur)
        elif cur and scores and not re.match(r"\s*[*(]", line) and "Tie" not in line:
            name = line[:re.search(SCORE, line).start()].strip()
            if not name:  # name wrapped onto the next line
                name = lines[i + 1].strip()
            groups[cur].append((name, scores))
        elif cur and groups[cur] and not (len(line.split()) <= 3 and not scores):
            cur = None  # anything else after the rows ends the table
    rows = []
    for g in order:
        teams = [n for n, _ in groups[g]]
        n = len(teams)
        cells = {}
        for i, (name, scores) in enumerate(groups[g]):
            assert len(scores) >= n - 1, f"{year} group {g}: row {name} has {len(scores)} scores, needs {n - 1}"
            for j, sc in zip([j for j in range(n) if j != i], scores):
                cells[i, j] = split_score(sc)[:2]
        for i in range(n):
            for j in range(i + 1, n):
                assert cells[i, j] == cells[j, i][::-1], f"{year} group {g}: {teams[i]} v {teams[j]} {cells[i, j]} != {cells[j, i]}"
                rows.append(dict(stage=stages[g], group="Group " + g, when="", left=teams[i], left_score=cells[i, j][0],
                                 right=teams[j], right_score=cells[i, j][1], left_pen="", right_pen="", evidence_url=url,
                                 evidence_kind="board"))
    for label, left, score, right in ladder:
        ls, rs, lp, rp = split_score(score)
        rows.append(dict(stage=ladder_stage, group=label, when="", left=left, left_score=ls, right=right,
                         right_score=rs, left_pen=lp, right_pen=rp, evidence_url=url, evidence_kind="board"))
    return rows


def parse_1999():
    """1999 log names carry the two teams but no score: pairings only."""
    rows = []
    for path in (DATA / "listings" / "todo-1999.txt").read_text().splitlines():
        rel = path.split("/RoboCup/1999/", 1)[1]
        m = re.match(r"(group[A-H]|finals|consolation)/(.+?)-vs-(.+?)\.rcg\.gz$", rel)
        if not m or m.group(2).startswith("test"):
            continue
        folder, left, right = m.groups()
        right, _, part = right.partition("-")  # "-a", "-2", "-B-Final": replays/parts of one fixture
        stage, group = ("Group stage", "Group " + folder[-1]) if folder.startswith("group") else (folder.capitalize(), "")
        half = "first_half" if re.search(r"1sthalf|firsthalf", part, re.I) else \
            "second_half" if re.search(r"2ndhalf|secondhalf", part, re.I) else "full"  # halves are not paired: names don't say which go together
        rows.append(dict(stage=stage, group=group, when=part, left=left, left_score="", right=right, right_score="",
                         left_pen="", right_pen="", evidence_url=HOST + path.rsplit("/", 1)[0] + "/",
                         evidence_kind="log", logs=[("rcg", half, HOST + path)]))
    return rows


def parse():
    out = DATA / "matches"
    out.mkdir(exist_ok=True)
    logs, names = [], collections.defaultdict(set)
    for year in range(1997, 2027):
        if year == 2020:
            continue
        if year in BOARDS:
            rows = parse_board(year)
        elif year == 1998:
            rows = parse_1998()
        elif year == 1999:
            rows = parse_1999()
        else:
            rows = parse_listing(year, "todo" if year < 2004 else "main")
        # the id is the position in a fixed sort; the file keeps the parser's order, which render relies on
        for n, r in enumerate(sorted(rows, key=lambda r: tuple(str(r[f]) for f in ("stage", "group", "when", "left", "right"))), 1):
            r["match_id"] = f"{year}-{n}"
            logs += [(r["match_id"], *log) for log in r.get("logs", [])]
            for side in ("left", "right"):
                names[key(r[side], True), r[side]].add(year)
        with open(out / f"{year}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"{year}: {len(rows)} matches, {len({(r['stage'], r['group']) for r in rows})} groups/rounds")
    with open(DATA / "match_logs.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["match_id", "kind", "part", "url"])
        w.writerows(logs)
    with open(DATA / "team_names.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["key", "name", "first_year", "last_year"])
        w.writerows(sorted((k, n, min(ys), max(ys)) for (k, n), ys in names.items()))
    print(f"match_logs.csv: {len(logs)} logs; team_names.csv: {len(names)} spellings")



# ---------------------------------------------------------------- countries and flags

COUNTRIES = {  # name -> (ISO code used for the file name, Wikimedia Commons file)
    "Australia": "au", "Austria": "at", "Belgium": "be", "Brazil": "br", "Canada": "ca", "China": "cn",
    "Finland": "fi", "France": "fr", "Germany": "de", "Iran": "ir", "Italy": "it", "Japan": "jp",
    "Mexico": "mx", "Netherlands": "nl", "Portugal": "pt", "Romania": "ro", "Russia": "ru", "Singapore": "sg",
    "South Korea": "kr", "Spain": "es", "Sweden": "se", "Thailand": "th", "Turkey": "tr",
    "United Kingdom": "gb", "United States": "us", "Egypt": "eg", "India": "in", "Latvia": "lv",
    "Malaysia": "my", "Poland": "pl", "Ukraine": "ua",
}
COMMONS = {"China": "Flag_of_the_People's_Republic_of_China.svg", "Netherlands": "Flag_of_the_Netherlands.svg",
           "United Kingdom": "Flag_of_the_United_Kingdom.svg", "United States": "Flag_of_the_United_States.svg"}
CODES = {"USA": "United States", "GER": "Germany", "JPN": "Japan", "ESP": "Spain", "AUS": "Australia",
         "ITA": "Italy", "CAN": "Canada", "FRA": "France", "SWE": "Sweden", "FIN": "Finland", "NED": "Netherlands",
         "BRA": "Brazil", "UK": "United Kingdom", "Espana": "Spain"}


def key(name, strip_year=False):
    """Comparison key: case, accents and punctuation ignored; optionally the trailing year too."""
    import unicodedata
    k = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    k = re.sub(r"[^a-z0-9]", "", k)
    if strip_year:
        k = k if k.isdigit() else re.sub(r"(19|20)?\d\d$", "", k) or k  # "051" is a name, not a year
        k = ALIASES().get(k, k)
    return k


def ALIASES(cache={}):
    if not cache:
        with open(DATA / "aliases.csv") as fh:
            cache.update((r["alias"], r["key"]) for r in csv.DictReader(fh))
    return cache


SOURCE_KINDS = (  # strongest evidence first
    "team_site", "rcss_site",  # rcss_site: the official 2D league site
    "robocup_site",  # official RoboCup pages, team description papers and information PDFs
    "wikipedia", "personal_communication", "other")


def harvest_countries():
    """data/teams.csv: every team->country statement found in the saved sources (nothing is guessed)."""
    raw, found = DATA / "raw", []

    def add(year, team, country, source, kind):
        country = CODES.get(country.strip(), country.strip())
        if country in COUNTRIES and team.strip():
            found.append((key(team, True), year, country, team.strip(), source, kind))

    wiki = "https://en.wikipedia.org/wiki/RoboCup_2D_Soccer_Simulation_League"
    year = None
    for line in (raw / "wiki-league.txt").read_text().splitlines():
        m = re.match(r"\|\s*((?:19|20)\d\d)\b", line)
        if m:
            year = int(m.group(1))
        m = re.search(r"\{\{flagicon\|([^|}]+)[^}]*\}\}'*<br />\s*(.+)", line)
        if m and year:
            add(year, m.group(2), m.group(1), wiki, "wikipedia")
    for m in re.finditer(r"\{\{flagicon\|([^|}]+)\}\}\s*([^|}<\n]+)", (raw / "wiki-1998.txt").read_text()):
        add(1998, m.group(2), m.group(1), "https://en.wikipedia.org/wiki/1998_Robocup_2D_Soccer_Simulation_League", "wikipedia")
    for m in re.finditer(r"([^;=#\n]+?) = ([A-Za-z ]+)", (DATA / "manual" / "1997-board.txt").read_text().split("\n\n")[0]):
        add(1997, m.group(1), m.group(2), BOARDS[1997][1], "robocup_site")
    for m in re.finditer(r"^-(.+?) \((.+?)\)", _text(raw / "ssim-2022-qualified.html"), re.M):
        add(2022, m.group(1), m.group(2), "https://ssim.robocup.org/2022/04/05/qualified-teams-robocup-2022-soccer-simulation-2d/", "rcss_site")
    for m in re.finditer(r"^\s*(.+?) \| .*? \| ([A-Za-z ]+?) \|", _text(raw / "ssim-2025-qualified.html"), re.M):
        add(2025, m.group(1), m.group(2), "https://ssim.robocup.org/2025/04/14/robocup2025-2d-qualified-teams/", "rcss_site")
    for m in re.finditer(r"●\s+(.+?)\(.*?\s+([A-Z][a-z]+)\)", (raw / "rcss-2024-board.txt").read_text()):
        add(2024, m.group(1), m.group(2), BOARDS[2024][1], "robocup_site")
    part = (raw / "rcss-2025-board.txt").read_text().split("Participating Teams")[1].split("Before the tournament")[0]
    for line in part.splitlines():
        f = re.split(r"\s{2,}", line.strip())
        if len(f) == 3:
            add(2025, f[0], f[2], BOARDS[2025][1], "robocup_site")
    rows = sorted(set(found))
    with open(DATA / "teams.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["key", "year", "country", "name_in_source", "source", "source_kind"])
        w.writerows(rows)
    print(f"teams.csv: {len(rows)} statements, {len({r[0] for r in rows})} teams")


def _text(path):
    import html
    s = path.read_text(errors="replace")
    m = re.search(r"<article[^>]*>(.*?)</article>", s, re.S)
    s = m.group(1) if m else s
    s = re.sub(r"</t[dh]>", " | ", s)
    s = re.sub(r"</(tr|p|h\d|li|div)>|<br ?/?>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def load_countries():
    """key -> [(year, country, source, source_kind)]: the statements country_of chooses from, each with its evidence."""
    by_key = collections.defaultdict(list)
    with open(DATA / "teams.csv") as fh:
        for r in csv.DictReader(fh):
            by_key[r["key"]].append((int(r["year"]), r["country"], r["source"], r["source_kind"]))
    # team description papers: the country of the team's institution
    with open(DATA / "institutions.csv") as fh:
        inst = {r["id"]: r["country"] for r in csv.DictReader(fh)}
    tdp, papers = collections.defaultdict(set), collections.defaultdict(set)
    for r in load_team_info():
        for y in range(int(r["year_from"]), int(r["year_to"]) + 1):
            tdp[r["key"], y, r["source_kind"]].add(inst.get(r["institution_id"], ""))
            papers[r["key"], y, r["source_kind"]].add(r["source"])
    for (k, y, kind), cs in tdp.items():
        if len(cs) == 1 and "" not in cs:  # joint teams from two countries: no flag
            by_key[k].append((y, cs.pop(), min(papers[k, y, kind]), kind))
    return by_key


def load_team_info():
    """data/team_info.csv, with each key resolved through aliases.csv (the file keeps the paper's spelling)."""
    with open(DATA / "team_info.csv") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["key"] = ALIASES().get(r["key"], r["key"])
    return rows


def country_of(team, year, table, with_source=False):
    """Statement for that year or the nearest earlier one, else the earliest later one.

    Of several statements for that year, the strongest source (SOURCE_KINDS) wins.
    Returns the country, or (country, source, source_kind) with `with_source`; None when no statement exists.
    """
    ev = table.get(key(team, True), [])
    if not ev:
        return None
    nearest = max((e[0] for e in ev if e[0] <= year), default=min(e[0] for e in ev))
    _, country, source, kind = min((e for e in ev if e[0] == nearest), key=lambda e: (SOURCE_KINDS.index(e[3]), e))
    return (country, source, kind) if with_source else country


def fetch_flags(countries):
    import urllib.parse, urllib.request
    out = ROOT / "results" / "flags"
    out.mkdir(parents=True, exist_ok=True)
    for c in sorted(countries):
        dest = out / f"{COUNTRIES[c]}.png"
        if dest.exists():
            continue
        name = COMMONS.get(c, f"Flag_of_{c.replace(' ', '_')}.svg")
        url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(name) + "?width=40"
        req = urllib.request.Request(url, headers={"User-Agent": "flag-fetch/1.0 (results pages)"})
        data = urllib.request.urlopen(req, timeout=60).read()
        assert data[:4] == b"\x89PNG", f"{c}: not a PNG"
        dest.write_bytes(data)
        print("flag", dest.name)


# ---------------------------------------------------------------- rendering

def load_matches(year):
    with open(DATA / "matches" / f"{year}.csv") as fh:
        rows = list(csv.DictReader(fh))
    # one spelling per team within a year: the most frequent one
    spell = collections.defaultdict(collections.Counter)
    for r in rows:
        for side in ("left", "right"):
            spell[key(r[side])][r[side]] += 1
    for r in rows:
        for side in ("left", "right"):
            r[side] = spell[key(r[side])].most_common(1)[0][0]
    return rows


def winner(r):
    """'left', 'right' or None (draw / undecided / no score)."""
    if r["left_score"] == "":
        return None
    a, b = int(r["left_score"]), int(r["right_score"])
    if a == b and r["left_pen"] != "":
        a, b = int(r["left_pen"]), int(r["right_pen"])
    return "left" if a > b else "right" if b > a else None


def standings(rows):
    t = collections.defaultdict(lambda: dict(P=0, W=0, D=0, L=0, GF=0, GA=0))
    for r in rows:
        if r["left_score"] == "":
            t[r["left"]], t[r["right"]]
            continue
        a, b = int(r["left_score"]), int(r["right_score"])
        for team, f, g in ((r["left"], a, b), (r["right"], b, a)):
            s = t[team]
            s["P"] += 1; s["GF"] += f; s["GA"] += g
            s["W" if f > g else "D" if f == g else "L"] += 1
    for s in t.values():
        s["GD"], s["Pts"] = s["GF"] - s["GA"], 3 * s["W"] + s["D"]
    return sorted(t.items(), key=lambda kv: (-kv[1]["Pts"], -kv[1]["GD"], -kv[1]["GF"], kv[0].lower()))


def when_date(w):
    import datetime
    for pat, fmt in ((r"^(\d{8})", "%Y%m%d"), (r"^(\d{4}\w{3}\d\d)", "%Y%b%d"), (r"^(\d{4}-\d\d-\d\d)", "%Y-%m-%d")):
        m = re.match(pat, w)
        if m:
            try:
                return datetime.datetime.strptime(m.group(1), fmt).date()
            except ValueError:
                pass
    return None


def pretty(name):
    """'MainRound' -> 'Main round', 'Places-9-to-12' -> 'Places 9 to 12', 'GroupK' -> 'Group K'."""
    if re.fullmatch(r"DE-R\d|[WL]R\d[AB]?|[WL]P?F", name):
        return name  # double-elimination folder codes, kept as archived
    if when_date(name):
        return f"{when_date(name):%-d %B %Y}"
    name = re.sub(r"^[Gg]roup([A-Z0-9])", r"Group \1", name)
    name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", name).replace("-", " ")
    return name[:1].upper() + name[1:]


def is_table(g, stage, rs):
    """Whether a group's games get a standings table (a round robin), not a plain list of matches."""
    n = len({t for r in rs for t in (r["left"], r["right"])})
    return n >= 3 and rs[0]["left_score"] != "" and re.search(
        r"group|places|qualification|^mainround$|^consolationround$", g or stage, re.I)


def final_of(rows):
    """The match that decided the title, or None when the data does not label one."""
    finals = [r for r in rows if (r["group"] or r["stage"]).lower() in ("final", "f", "1st")]
    finals = finals or [r for r in rows if r["stage"] == "Finals"]
    return finals[-1] if finals else None


ROUNDS = 4  # bracket depth, as in Wikipedia's Round16 template


def side_of(game, team):
    return "left" if key(game["left"], True) == key(team, True) else "right"


def tie_winner(tie):
    """'left' or 'right' of the tie (its first game's sides), or None.

    The last decisive game settles it: that covers replays after a draw and a double-elimination final played
    twice (2009). A tie with no decisive game has no winner.
    """
    for g in reversed(tie["games"]):
        if winner(g):
            return side_of(tie["games"][0], g[winner(g)])
    return None


def bracket(final, pool):
    """Road to the final as a tree: a side's feeder is the latest earlier tie in `pool` that the team won.

    A tie is all the games of one round between the same two teams (one game, a two-game tie, a replay),
    placed in time at its last game. Derived from the results alone, so it also covers step ladders and double elimination (where it
    shows only the games the finalists came through). Returns (tie, [left feeder, right feeder]) or None.
    """
    by_pair = {}
    for r in sorted(pool, key=lambda r: r["when"]):  # stable: undated sources keep their own order
        k = (r["stage"], r["group"], frozenset((key(r["left"], True), key(r["right"], True))))
        t = by_pair.pop(k, None) or dict(stage=r["stage"], group=r["group"], left=r["left"], right=r["right"], games=[])
        t["games"].append(r)
        by_pair[k] = t  # re-inserted last: dict order is the order of each tie's last game
    ties = list(by_pair.values())
    top = next(i for i, t in enumerate(ties) if any(g is final for g in t["games"]))
    used = {top}

    def build(i, depth):
        kids = []
        for side in ("left", "right"):
            kid = None
            if depth + 1 < ROUNDS:
                for j in range(i - 1, -1, -1):
                    w = tie_winner(ties[j])
                    if w and j not in used and key(ties[j][w], True) == key(ties[i][side], True):
                        used.add(j)
                        kid = build(j, depth + 1)
                        break
            kids.append(kid)
        return ties[i], kids

    tree = build(top, 0)
    return tree if any(tree[1]) else None


# Adapted from FIFA's men's ranking "SUM" (P = Pbefore + I * (W - We)):
# https://digitalhub.fifa.com/m/f99da4f73212220/original/edbm045h0udbwkqew35a-pdf.pdf
RATING_START, RATING_SCALE = 1200, 600
IMPORTANCE, IMPORTANCE_QUALIFICATION = 50, 25  # no friendlies, and no quarter-finals in a double elimination or step ladder
UPSET = 0.25  # an upset: the winner's expected result was below this (about 286 points behind)


def expected(a, b):
    """Expected result (0..1) of a team rated `a` against one rated `b`."""
    return 1 / (10 ** (-(a - b) / RATING_SCALE) + 1)


def is_knockout(r):
    """Whether a match belongs to a knockout round, where no team loses rating points. 2002 labels no rounds: none."""
    if re.search("places|relegation", r["group"], re.I):
        return False
    return bool(re.search(r"^(knockout stage|finals?|elimination|winnerround|loserround|round\d[a-c])$|step ladder", r["stage"], re.I))


def ratings():
    """match_id -> (left rating, right rating, left's expected result, upset) before each scored match, in playing order.

    `upset` is None where it is not judged: a match with no winner, a qualification match, or a team in its first
    tournament (its rating is still the starting one). Undated years are in playing order by stage, but not within
    it: a round robin's matches all use the ratings from before the stage.
    """
    rating, first, out = {}, {}, {}

    def play(year, rows):
        change = collections.Counter()
        for r in rows:
            a, b = key(r["left"], True), key(r["right"], True)
            for k in (a, b):
                rating.setdefault(k, RATING_START)
                first.setdefault(k, year)
            we = expected(rating[a], rating[b])
            diff = int(r["left_score"]) - int(r["right_score"])
            wa = 1 if diff > 0 else 0 if diff < 0 else 0.5
            wb, won = 1 - wa, winner(r)
            if not diff and won:  # shoot-out: half a win for the winner, a draw for the loser
                wa, wb = (0.75, 0.5) if won == "left" else (0.5, 0.75)
            qualification = r["stage"] == "Qualification"
            judged = won and not qualification and year not in (first[a], first[b])
            out[r["match_id"]] = (rating[a], rating[b], we, (we if won == "left" else 1 - we) < UPSET if judged else None)
            i = IMPORTANCE_QUALIFICATION if qualification else IMPORTANCE
            for k, d in ((a, i * (wa - we)), (b, i * (wb - (1 - we)))):
                change[k] += max(d, 0) if is_knockout(r) else d
        for k, d in change.items():
            rating[k] += d

    for path in sorted((DATA / "matches").glob("*.csv")):
        rows = [r for r in load_matches(path.stem) if r["left_score"] != "" and key(r["left"], True) != key(r["right"], True)]
        rows.sort(key=lambda r: r["when"])  # stable: undated sources keep their own order
        step = lambda r: r["stage"] if not r["when"] and not is_knockout(r) else r["match_id"]  # noqa: E731
        for _, group in itertools.groupby(rows, key=step):
            play(int(path.stem), list(group))
    return out


def bracket_grid(tree):
    """Lay the tree out as rows x rounds: {(row, column): (match, side)}, final in the last column."""
    def depth(n):
        return 1 + max((depth(k) for k in n[1] if k), default=0)
    cols, grid = depth(tree), {}

    def place(n, top, col):
        h = 0
        for k in filter(None, n[1]):
            h += (1 if h else 0) + place(k, top + h + (1 if h else 0), col - 1)
        h = max(h, 2)
        mid = top + h // 2 - 1  # the two teams of a match sit together, centred on its feeders
        grid[mid, col], grid[mid + 1, col] = (n[0], "left"), (n[0], "right")
        return h

    return place(tree, 0, cols - 1), cols, grid


def render(year, comp, podium, countries, used):
    rows = load_matches(year)
    scored = [r for r in rows if r["left_score"] != ""]

    def team(name, bold=False):
        c = country_of(name, year, countries)
        label = f"**{name}**" if bold else name
        if not c:
            used["unresolved"][key(name, True)].add((year, name))
            return label
        used["countries"].add(c)
        return f"![{c}](flags/{COUNTRIES[c]}.png) {label}"

    def host():
        c = comp["country"]
        if c in COUNTRIES:
            used["countries"].add(c)
            return f"![{c}](flags/{COUNTRIES[c]}.png) {comp['city']}, {c}"
        return comp["city"]

    def table(rs, note=True):
        out = ["| Pos | Team | Pld | W | D | L | GF | GA | GD | Pts |", "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for i, (name, s) in enumerate(standings(rs), 1):
            out.append(f"| {i} | {team(name)} | {s['P']} | {s['W']} | {s['D']} | {s['L']} | {s['GF']} | {s['GA']} | {s['GD'] and format(s['GD'], '+d') or 0} | {s['Pts']} |")
        pairs = collections.Counter(frozenset((r["left"], r["right"])) for r in rs)
        rep = [" v ".join(sorted(p)) for p, c in pairs.items() if c > 1]
        if note and rep and len(rep) < len(pairs):
            out += ["", f"Pairings with more than one archived game (all are counted above): {'; '.join(sorted(rep))}."]
        return out

    def match_list(rs, rounds=True):
        dated = any(when_date(r["when"]) for r in rs)
        out = ["| " + "Round | " * rounds + "Date | " * dated + "Team 1 | Score | Team 2 |",
               "|" + "---|" * rounds + "---|" * dated + "---:|:---:|---|"]
        for r in rs:
            w = winner(r)
            score = "v" if r["left_score"] == "" else f"{r['left_score']}–{r['right_score']}"
            if r["left_pen"] != "":
                score += f" ({r['left_pen']}–{r['right_pen']} {comp['decider']})"
            d = when_date(r["when"])
            out.append("| " + f"{pretty(r['group']) or pretty(r['stage'])} | " * rounds
                       + (f"{d:%-d %B} | " if d else " | ") * dated
                       + f"{team(r['left'], w == 'left')} | {score} | {team(r['right'], w == 'right')} |")
        return out

    def bracket_table(tree):
        height, cols, grid = bracket_grid(tree)
        heads = []
        for c in range(cols):
            names = list(dict.fromkeys(pretty(t["group"]) or pretty(t["stage"])
                                       for (_, cc), (t, _) in sorted(grid.items()) if cc == c))
            codes = [re.fullmatch(r"(\D+)(\d+)", n) for n in names]
            if len(names) > 2 and all(codes) and len({m.group(1) for m in codes}) == 1:  # E1 ... E8 -> E1–E8
                names = [f"{names[0]}–{names[-1]}"]
            heads.append(" / ".join(names))
        out = ["| " + " | ".join(f"{h} | " for h in heads) + " |", "|" + "---|---:|" * cols]
        for row in range(height):
            cells = []
            for c in range(cols):
                if (row, c) not in grid:
                    cells.append(" | ")
                    continue
                t, side = grid[row, c]
                scores = []
                for g in t["games"]:
                    gs = side_of(g, t[side])
                    scores.append(g[gs + "_score"] + (f" ({g[gs + '_pen']})" if g[gs + "_pen"] != "" else ""))
                cells.append(f"{team(t[side], tie_winner(t) == side)} | {', '.join(scores)}")
            out.append("| " + " | ".join(cells) + " |")
        return out

    teams = {key(t) for r in rows for t in (r["left"], r["right"])}
    title = f"{year} RoboCup 2D Soccer Simulation League"
    p = podium.get(year, ["", "", ""])
    L = [f"# {title}", ""]
    L += [f"The **{title}** was the 2D soccer simulation competition of RoboCup {year}, held in {comp['city']}"
          + (f", {comp['country']}" if comp["country"] not in ("", comp["city"]) else "") + ". "
          + (f"{p[0]} won the title, ahead of {p[1]} and {p[2]}." if p[0] else ""), ""]
    L += ["| | |", "|---|---|", f"| Host | {host()} |"]
    if comp["dates"]:
        L.append(f"| Dates | {comp['dates']} |")
    days = sorted(d for d in (when_date(r["when"]) for r in rows) if d)
    if days:
        L.append(f"| Archived matches played | {days[0]:%-d %B %Y} – {days[-1]:%-d %B %Y} (log timestamps) |")
    L.append(f"| Teams | {comp['teams'] or len(teams)}{'' if comp['teams'] else ' (appearing in the results below)'} |")
    for label, name in zip(("Champion", "Runner-up", "Third place"), p):
        if name:
            L.append(f"| {label} | {team(name)} |")
    L.append(f"| Matches recorded | {len(rows)} |")
    if scored:
        goals = sum(int(r["left_score"]) + int(r["right_score"]) for r in scored)
        L.append(f"| Goals scored | {goals} ({goals / len(scored):.2f} per match) |")
    prev, nxt = year - 1, year + 1
    nav = []
    if prev >= 1997:
        nav.append(f"← [{prev}]({prev}-robocup-2d-soccer-simulation-league.md)")
    if nxt <= 2026:
        nav.append(f"[{nxt}]({nxt}-robocup-2d-soccer-simulation-league.md) →")
    L += [f"| Editions | {' · '.join(nav)} |", ""]

    stages = collections.OrderedDict()
    for r in rows:
        stages.setdefault(r["stage"], collections.OrderedDict()).setdefault(r["group"], []).append(r)
    L += ["## Format", "", comp["format"] or "The competition was played in the following rounds, in this order: "
          + ", ".join(pretty(s) for s in stages) + ".", ""]
    if comp["note"]:
        L += [comp["note"], ""]
    if any(re.fullmatch(r"DE-R\d|[WL]R\d[AB]?|[WL]P?F", r["group"]) for r in rows):
        L += ["The elimination stage was a double-elimination bracket. Its rounds are labelled with the archive's "
              "folder codes: `DE-R0` (opening round), `WR…` and `WF` (winners' side and its final), `LR…`, `LPF` and "
              "`LF` (losers' side).", ""]
    final = final_of(rows)
    tree = final and bracket(final, [r for st, gs in stages.items() for g, rs in gs.items()
                                     if not is_table(g, st, rs) for r in rs])
    for stage, groups in stages.items():
        L += [f"## {pretty(stage)}", ""]
        if tree and stage == final["stage"]:
            L += ["### Bracket", "",
                  "The road to the final, built from the results: each side comes from the last earlier game it won. "
                  "Winners are in bold; a number in brackets is the " + comp["decider"] + " score. Where two teams met more "
                  "than once in a round, the scores of all their games are given.", ""]
            L += bracket_table(tree) + [""]

            def games(n):
                return n[0]["games"] + [g for k in n[1] if k for g in games(k)]
            shown = {id(g) for g in games(tree)}
            third = [r for r in rows if re.match(r"(3rd|third).*place", r["group"], re.I) and id(r) not in shown]
            if third:  # in a step ladder the game for third place is a step, and already in the bracket
                L += ["Third place:", ""] + match_list(third, rounds=False) + [""]
            L += ["### Matches", ""]
        loose = []
        for g in sorted(groups, key=lambda g: (len(g), g)) if all(re.match(r"group", g, re.I) for g in groups) else groups:
            rs = groups[g]
            if is_table(g, stage, rs):
                if g:
                    L += [f"### {pretty(g)}", ""]
                L += table(rs) + [""] + match_list(rs, rounds=False) + [""]
            else:
                loose += rs
        if loose:
            L += match_list(loose) + [""]

    L += ["## Final standings", ""]
    ranking = comp["ranking"].split(";") if comp["ranking"] else []
    if ranking:
        L += ["| Rank | Team |", "|---:|---|"] + [f"| {i} | {team(n.strip())} |" for i, n in enumerate(ranking, 1)] + [""]
    elif p[0]:
        L += ["| Rank | Team |", "|---:|---|"] + [f"| {i} | {team(n)} |" for i, n in enumerate(p, 1)] + [""]
    if scored:
        L += ["### Overall record", "",
              "All recorded matches of the tournament added together; matches decided after a draw count as draws. "
              "The order is by points, goal difference and goals scored, and is not the official ranking.", ""]
        L += table(scored, note=False) + [""]

    L += ["## References", ""]
    refs = collections.OrderedDict()
    for r in rows:
        refs.setdefault(r["evidence_url"], pretty(r["stage"]) + (" – " + pretty(r["group"]) if r["group"] else ""))
    folded = collections.OrderedDict()
    for url, label in refs.items():  # one line per archive folder, or per document
        folded.setdefault(url, label if url.endswith("/") else "Match results")
    for url, label in folded.items():
        L.append(f"- {label}: <{url.replace(' ', '%20')}>")
    for extra in filter(None, comp["sources"].split(" ")):
        L.append(f"- <{extra}>")
    L += ["- Champions list: <https://ssim.robocup.org/soccer-simulation-2d/2d-awards/>",
          "- Host cities: <https://www.robocup.org/past_robocup_events>", ""]
    (ROOT / "results" / f"{year}-robocup-2d-soccer-simulation-league.md").write_text("\n".join(L))
    return rows


def load_podium():
    import html
    s = (DATA / "raw" / "ssim-awards.html").read_text(errors="replace")
    pod = {}
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", s, re.S):
        c = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
        if len(c) >= 4 and re.fullmatch(r"(19|20)\d\d", c[0]) and int(c[0]) not in pod:
            pod[int(c[0])] = c[1:4]
    return pod


def load_competitions():
    with open(DATA / "competitions.csv") as fh:
        return {int(r["year"]): r for r in csv.DictReader(fh)}


def render_all():
    comps, podium, countries = load_competitions(), load_podium(), load_countries()
    used = dict(countries=set(), unresolved=collections.defaultdict(set))
    for year in sorted(comps):
        if year != 2020:  # the 2020 page is written by hand: the event was cancelled
            render(year, comps[year], podium, countries, used)
    used["countries"].add("France")  # 2020 page
    fetch_flags(used["countries"])
    lines = ["# Teams without a verified country", "",
             "No flag is shown for these teams because none of the saved sources states their country. "
             "Add a row to `data/teams.csv` (key, year, country, name, source, source_kind) and run "
             "`python3 scripts/build_pages.py render` to fill one in.", "", "| Key | Appears as | Years |", "|---|---|---|"]
    for k in sorted(used["unresolved"]):
        seen = used["unresolved"][k]
        years = sorted({y for y, _ in seen})
        lines.append(f"| `{k}` | {', '.join(sorted({n for _, n in seen}))} | {', '.join(map(str, years))} |")
    (ROOT / "unresolved-teams.md").write_text("\n".join(lines) + "\n")
    print(f"rendered {len(comps) - 1} pages; {len(used['unresolved'])} teams unresolved; {len(used['countries'])} flags")


def check():
    """The archived final must have been won by the champion on the official awards page."""
    podium, bad = load_podium(), 0
    for year in sorted(podium):
        path = DATA / "matches" / f"{year}.csv"
        if not path.exists():
            continue
        rows = load_matches(year)
        r = final_of(rows)
        if not r:
            print(f"{year}: no final found in the data (champion per awards page: {podium[year][0]})")
            continue
        if r["left_score"] == "":
            print(f"{year}: archived logs carry no scores (champion per awards page: {podium[year][0]})")
            continue
        w = winner(r)
        won = r[w] if w else "undecided"
        ok = w and key(won, True) == key(podium[year][0], True)
        bad += not ok
        print(f"{year}: final {r['left']} {r['left_score']}-{r['right_score']} {r['right']} -> {won}; awards page: {podium[year][0]} {'OK' if ok else 'MISMATCH'}")
    rows = load_matches(1997)  # a plain 16-team knockout: 8 + 4 + 2 + 1 games, the third-place game left out
    height, cols, grid = bracket_grid(bracket(final_of(rows), [r for r in rows if r["stage"] == "Knockout stage"]))
    assert (cols, len(grid)) == (4, 30) and sum(c == 0 for _, c in grid) == 16, "1997 bracket"
    # the worked example in FIFA's document: 1300 beats 1500 in a qualifier and wins 17 points
    assert round(IMPORTANCE_QUALIFICATION * (1 - expected(1300, 1500))) == 17, "rating formula"
    for f in sorted((ROOT / "results").glob("*.md")):
        text = f.read_text()
        for flag in set(re.findall(r"\]\((flags/[a-z]+\.png)\)", text)):
            assert (ROOT / "results" / flag).exists(), f"{f.name}: missing {flag}"
        assert "## References" in text and "<http" in text.split("## References")[1], f"{f.name}: no references"
    bad += check_data()
    print("mismatches:", bad)
    return bad


def check_data():
    """Evidence and identity rules of the CSVs the website imports; returns the number of problems."""
    problems = []
    with open(DATA / "match_logs.csv") as fh:
        logs = list(csv.DictReader(fh))
    ids, games = collections.Counter(), collections.Counter()
    for path in sorted((DATA / "matches").glob("*.csv")):
        with open(path) as fh:
            for r in csv.DictReader(fh):
                ids[r["match_id"]] += 1
                if r["when"]:
                    games[path.stem, r["when"], r["left"], r["left_score"], r["right"], r["right_score"]] += 1
                if r["evidence_kind"] not in KINDS:
                    problems.append(f"{r['match_id']}: evidence_kind {r['evidence_kind']!r}")
                elif r["evidence_kind"] != "log" and not r["evidence_url"]:
                    problems.append(f"{r['match_id']}: no evidence_url")
    logged = {l["match_id"] for l in logs}
    for path in sorted((DATA / "matches").glob("*.csv")):
        with open(path) as fh:
            problems += [f"{r['match_id']}: log row with no file in match_logs.csv" for r in csv.DictReader(fh)
                         if r["evidence_kind"] == "log" and r["match_id"] not in logged]
    problems += [f"match_id {i} used {n} times" for i, n in ids.items() if n > 1]
    problems += [f"{g[0]}: game {' '.join(g[1:])} listed {n} times" for g, n in games.items() if n > 1]
    problems += [f"match_logs.csv: {u} listed {n} times" for u, n in collections.Counter(l["url"] for l in logs).items() if n > 1]
    problems += [f"match_logs.csv: unknown match {i}" for i in logged - set(ids)]
    parts = {(l["match_id"], l["kind"], l["part"]) for l in logs}
    problems += [f"{i}: first half with no second half" for i, k, p in parts if p == "first_half" and (i, k, "second_half") not in parts]
    problems += [f"match_logs.csv: {l['match_id']} kind {l['kind']!r} part {l['part']!r}" for l in logs
                 if l["kind"] not in ("rcg", "rcl") or l["part"] not in ("full", "first_half", "second_half")]

    import datetime
    with open(DATA / "institutions.csv") as fh:
        inst = list(csv.DictReader(fh))
    info = load_team_info()
    for name, rows in (("institutions.csv", inst), ("team_info.csv", info)):
        for r in rows:
            label = f"{name}: {r.get('id') or r['key'] + ' ' + r['year_from']}"
            try:
                datetime.date.fromisoformat(r["retrieved"])
            except ValueError:
                problems.append(f"{label}: retrieved {r['retrieved']!r} is not an ISO date")
            if not r["source"].strip() or r["source_kind"] not in SOURCE_KINDS:
                problems.append(f"{label}: source {r['source']!r}, source_kind {r['source_kind']!r}")
    with open(DATA / "teams.csv") as fh:
        problems += [f"teams.csv: {r['key']} {r['year']}: source {r['source']!r}, source_kind {r['source_kind']!r}"
                     for r in csv.DictReader(fh) if not r["source"].strip() or r["source_kind"] not in SOURCE_KINDS]
    stated = collections.defaultdict(set)
    for k, ev in load_countries().items():
        for y, country, _, kind in ev:
            stated[k, y, kind].add(country)
    problems += [f"{k} {y}: {kind} sources state {sorted(cs)}" for (k, y, kind), cs in stated.items() if len(cs) > 1]
    ids_inst = {r["id"] for r in inst}
    problems += [f"institutions.csv: id {i} used {n} times" for i, n in collections.Counter(r["id"] for r in inst).items() if n > 1]
    problems += [f"team_info.csv: {r['key']} {r['year_from']}: unknown institution {r['institution_id']!r}"
                 for r in info if r["institution_id"] and r["institution_id"] not in ids_inst]
    claims = collections.defaultdict(set)  # one source's institutions for a team (a joint team names several)
    for r in info:
        if r["institution_id"]:
            claims[r["key"], r["source_kind"], r["source"], int(r["year_from"]), int(r["year_to"])].add(r["institution_id"])
    for (k, kind, src, y0, y1), a in claims.items():  # two sources of the same rank that disagree for the same years
        for (k2, kind2, src2, z0, z1), b in claims.items():
            if (k, kind) == (k2, kind2) and src < src2 and a != b and y0 <= z1 and z0 <= y1:
                problems.append(f"team_info.csv: {k} {y0}-{y1}: {sorted(a)} ({src}) v {sorted(b)} ({src2})")
    with open(DATA / "team_names.csv") as fh:
        known = {r["key"] for r in csv.DictReader(fh)}
    unlinked = sorted({r["key"] for r in info} - known)
    if unlinked:  # a research gap, not a pipeline error: not counted
        print(f"notice: {len(unlinked)} team_info keys match no team in the results: {', '.join(unlinked)}")
    import log_stats
    log_stats.selfcheck()
    scores = {}
    for path in sorted((DATA / "matches").glob("*.csv")):
        for r in load_matches(int(path.stem)):
            if r["left_score"] != "":
                scores[r["match_id"]] = dict(left=int(r["left_score"]), right=int(r["right_score"]))
    problems += log_stats.check_data(scores, logs)
    for p in problems:
        print(p)
    return len(problems)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit({"parse": parse, "countries": harvest_countries, "render": render_all, "check": check}[cmd]())
