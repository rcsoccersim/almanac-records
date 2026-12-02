# AGENTS.md

This file provides guidance to coding agents, such as Claude Code, when working with code in this repository.

## Project

Generates one Markdown page per RoboCup 2D Soccer Simulation League competition (1997-2026) in `results/`, modelled on the English Wikipedia article for the 1997 edition. `ROADMAP.md` holds the goal: stage one is these Markdown pages, and stage two (not started) converts them to Wikipedia pages.

Two rules from that goal shape the code:

- Every page is self-contained and ends with a `## References` section linking the evidence for its results.
- Nothing is guessed. A score, country or ranking appears only if a saved source states it. Teams with no stated country get no flag and are listed in `data/unresolved_teams.csv`.

## Commands

Python 3 standard library only; no dependencies, no build, no test suite.

```bash
python3 scripts/crawl_listings.py       # network: save archive directory listings to data/listings/ (skips years already saved)
python3 scripts/build_pages.py parse      # data/listings + data/raw + data/manual -> data/matches/<year>.csv, match_logs.csv, team_names.csv
python3 scripts/build_pages.py countries  # data/raw + data/manual -> data/teams.csv (overwrites it)
python3 scripts/build_pages.py render     # data/matches + data/*.csv -> results/*.md, data/unresolved_teams.csv; downloads missing flags
python3 scripts/build_pages.py check      # self-check; exit code = number of mismatches
python3 scripts/log_stats.py [--pilot] [year ...]  # network, hours: logs -> data/stats/<year>-{teams,agents,events,logs}.csv (skips years already saved)
```

`check` also runs `log_stats.selfcheck` (one tiny game in each log format) and `log_stats.check_data` (the rules of `data/stats/`).

`check` is the only verification: for each year it compares the winner of the archived final with the champion on the official awards page (`data/raw/ssim-awards.html`), and asserts that every page has its flag files and a references section. `check_data` adds the data rules the website relies on (unique `match_id`, evidence on every match, no game twice in a year, every `match_logs.csv` file listed once, of a known match, and a first half always with its second half, sources on every `institutions`/`team_info` row, a source and known `source_kind` on every `teams.csv` row, no conflicting institutions or countries at the same `source_kind`); each problem counts. `team_info` keys missing from `team_names.csv` print a notice and do not count. Run it after any change to parsing or rendering. Years without a final or without scores print a notice and are not counted as mismatches.

## Pipeline

`scripts/build_pages.py` is the whole pipeline; each stage reads files written by the one before, so stages can be rerun alone.

**Sources → `data/matches/<year>.csv`** (`parse`). One row per match, columns in `FIELDS`. `match_id` is `<year>-<n>`, `n` being the row's position after sorting on (stage, group, when, left, right); the file itself keeps the parser's order, which `render` relies on. `evidence_kind` is `log`, `board` or `table`; `log` rows keep their folder in `evidence_url` (the References section lists folders) and their files go to `data/match_logs.csv` (`match_id, kind, part, url`). `parse` also writes `data/team_names.csv` (every raw spelling per `key(name, True)`, with first and last year), so rerun `parse` after editing `aliases.csv`. The source differs by year, and `parse()` dispatches:

| Years | Parser | Source |
|---|---|---|
| 1997, 2024-2026 | `parse_board` | Text of an information board (cross tables plus final ladder), configured per year in `BOARDS` |
| 1998 | `parse_1998` | `data/raw/1998-TABLE.txt`, one line per half; halves are summed |
| 1999 | `parse_1999` | Listing file names, which carry pairings but no scores |
| 2000-2023 | `parse_listing` | Scores embedded in log file names (`<time>-<Left>_<goals>-vs-<Right>_<goals>.rcg.gz`); stage and group come from the directory path |
| 2020 | none | Cancelled. `results/2020-...md` is written by hand and skipped by `parse` and `render` |

`parse_listing` reads `data/listings/todo-<year>.txt` before 2004 and `main-<year>.txt` from 2004 (the archive keeps 1996-2003 in an unsorted `TODO` tree). It has year-specific branches for 2000, 2001 and 2002, and `SKIP_DIR` drops non-tournament folders (coach, tests, challenges, friendlies).

**Team identity** (`key`, `data/aliases.csv`). Log names spell teams inconsistently and often append the year. `key(name, True)` lowercases, strips punctuation and a trailing year (not when the name is all digits, like `051`), then applies `aliases.csv`. Countries, the podium check and `data/unresolved_teams.csv` all match on this key, so a team that fails to resolve usually needs an alias row, not a code change.

**Countries** (`data/teams.csv`). `countries` regenerates the file from the saved sources, so hand-added rows are lost on the next run of that command; `render` only reads it. Run `countries` after changing `aliases.csv` too: the file stores resolved keys. `load_countries` adds the country of the team's institution from `team_info.csv` (skipped when a joint team's institutions are in two countries). `country_of` takes the statement for that year or the nearest earlier one, else the earliest later one; of several for that year, the strongest `source_kind` wins, in the order of `SOURCE_KINDS`: `team_site`, `rcss_site` (official 2D league site), `robocup_site` (official RoboCup pages, team description papers and other information PDFs, so the information boards too), `wikipedia`, `personal_communication`, `other`. `harvest_countries` sets the kind of each source it reads; a new source needs one. `load_countries` keeps each statement's source (the paper URL for a team-paper country), and `country_of(..., with_source=True)` returns `(country, source, source_kind)`; almanac-web stores them as the evidence of a team's country. A new country also needs an entry in `COUNTRIES` (ISO code for the flag file name) and, if the Commons file is not `Flag_of_<Country>.svg`, in `COMMONS`.

**Ratings** (`ratings`, `expected`, `is_knockout`). FIFA's SUM adapted to this league; the README's *Ratings and upsets* states the rules and the constants sit above `expected`. `is_knockout` decides where no points are lost; `is_table` is a different question (a round robin gets a table). The order is `when`, or file order by stage in undated years. `check` asserts the worked example from FIFA's document. Only almanac-web uses `ratings`; no page does.

**Statistics** (`scripts/log_stats.py`). `one` fetches a match's logs into memory, computes and drops them; no log is ever written. The format is read from the first bytes, never from the extension or the year: ULG2 and ULG3 are binary (2000; 2001-2008), ULG4-6 text, 2008 has both, and the `.rcl` files of 2000 are game logs. `gate` refuses a log whose teams, final score or length are not the match row's. `STATS` is the only definition of each statistic (numerator, denominator, unit, exact or derived, which end is better); the CSV columns (`TEAM`, `AGENT`), almanac-web's tables, API and pages follow from it, so a new statistic is a column plus a `STATS` row, and a rerun of every year. A command received in cycle `t` is executed, and shown in the game log, in `t + 1`. Actions (kick, tackle, catch) come from the player's state flags, read on every frame, because a foul's tackle is on the second frame of its cycle. Goals come from the score, not the play mode: a golden goal has no `goal_l`/`goal_r`.

**Rendering** (`render`, `render_all`). Per-year prose and overrides live in `data/competitions.csv`, not in code: host, dates, `format` (replaces the generated round list), `note`, `ranking` (`;`-separated final ranking), `sources` (space-separated extra reference URLs) and `decider` (the label printed after a penalty/tie-break score). The podium comes from `ssim-awards.html`. Group tables are computed from the match rows by `standings`. Each group table is followed by its matches. The stage holding the final (`final_of`) opens with a bracket: `bracket` derives it from results alone (a side's feeder is the latest earlier tie that team won, at most `ROUNDS` columns deep), merging all games of a round between the same teams into one tie whose winner is that of the last decisive game; a third-place game outside the tree is listed under the bracket; `bracket_grid` lays it out as a pipe table. Years with no labelled final, no scores, or a final with no feeders (1999, 2002, 2014, 2015) get no bracket.

## Data folders

- `data/listings/`: crawler output, one path per line. Only directory listings are saved, never logs.
- `data/raw/`: saved copies of external sources. PDFs are git-ignored; their text extracts (`rcss-*-board.txt`) are versioned and are what the code reads.
- `data/manual/`: hand transcriptions (`1997-board.txt`). Lines starting with `#` are comments.
- `data/institutions.csv`, `data/team_info.csv`: hand-curated from the team description papers (TDPs) at `archive.robocup.info/Soccer/Simulation/2D/TDPs/RoboCup/`. No command writes them; `load_countries` reads them for countries and `check` validates them. One `team_info` row per paper and institution; `key` is `key(name_in_source, True)` before aliases (`load_team_info` applies `aliases.csv` when reading, so a TDP spelling is linked by an alias row, not by editing the key); `source` is the paper URL; `source_kind` is `robocup_site`. An institution is listed only if a paper header names it, and has a country only if a header states that country beside it. `base_code` is filled only where the paper states what its own team is built on. `architecture` is not filled yet (almanac-web already reads the column). Edit them by hand; keep a source on every row.
- Licenses are declared in `REUSE.toml` (REUSE spec): MIT by default, CC BY-SA 4.0 for `data/` and `results/`. A new file in `data/raw/` or `results/flags/` needs a matching annotation there with its owner and license (a copy of a source that states no license is `LicenseRef-NotLicensed`); `uvx reuse lint` checks it.
- `data/stats/`: generated by `log_stats.py` from the archive. Changing a rule there means deleting the files and running every year again.
- `data/matches/`, `data/match_logs.csv`, `data/team_names.csv`, `data/teams.csv`, `data/unresolved_teams.csv`, `results/*.md` except 2020: generated. Change the source or the code and regenerate, do not edit them.

## Documentation

- `README.md` is the description for people. Its *Repository layout* tree, *Usage* table, *Sources* table and *Known issues* list restate facts from the code and data, so update them in the same change that alters a command, a top-level folder, a source or a limitation. It quotes two counts, about 5,500 matches and about 150 teams without a country; refresh them when they move noticeably.
- `README.md` describes the repository as it is. All planning lives in `ROADMAP.md` (Now, Next, Later, Not planned, and Decisions, where a changed decision keeps its old form under **Was**). When an item is done, remove it from the roadmap and record it in `CHANGELOG.md`; when a decision changes, add its new form under **Now** rather than deleting the old one.
- `CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)) has one section per release tag, written for people who use the data. Add each release's section with `/changelog:update vX.Y.Z`; changes not yet released go under `[Unreleased]`.
- `CLAUDE.md` is a local symbolic link to this file, ignored through `.git/info/exclude` and not versioned. All agent guidance goes in `AGENTS.md`; never commit `CLAUDE.md` or any other agent-specific instruction file. A fresh clone has no link: create it with `ln -s AGENTS.md CLAUDE.md` and add `CLAUDE.md` to `.git/info/exclude`.

## Gotchas

- The sibling repository `../almanac-web` imports `build_pages.py` and calls `key`, `load_matches`, `load_competitions`, `load_countries`, `load_team_info`, `load_podium`, `country_of`, `winner`, `standings`, `pretty`, `when_date`, `is_table`, `final_of`, `bracket`, `tie_winner` and `ratings` (and the constants `COUNTRIES`, `SOURCE_KINDS` and `UPSET`), and reads every CSV in `data/`. It also imports `log_stats.py` (`STATS`, `TEAM`, `AGENT`, `EVENT`, `LOG`, `DERIVED_COLUMNS`, `LEADERS`). After changing one of them, run `ALMANAC_DIR=../../almanac-records uv run pytest -q` in `../almanac-web/backend` (without `ALMANAC_DIR` it tests the pinned release, not your change).
- **Data releases.** almanac-web pins this repository as a submodule at an annotated semver tag (`v0.1.0` is the first; `data-v1` to `data-v6` are older names of `v0.1.0` to `v0.6.0`, kept because they were pushed). A release is: `check` exits 0, the change is on `master`, `git tag -a vX.Y.Z`, add its section to `CHANGELOG.md` with `/changelog:update vX.Y.Z` and commit it, `git push origin master vX.Y.Z`; then move almanac-web's submodule to the new tag (see its `AGENTS.md`). Never move or delete a pushed tag: deploys are traced to it.
- The module docstring says years in `MANUAL` are never overwritten by `parse`, but `MANUAL` is unused: `parse` rewrites `1999.csv` from the listing like every other year.
- `render` needs network access the first time a new country appears (flag download from Wikimedia Commons).
- `.obsidian/` is git-ignored; the folder doubles as an Obsidian vault, so page links are relative Markdown links.
- The repository is named *almanac-records*; `origin` is `git@gitlab.com:robocup-simulation-league/almanac-records.git` (public), default branch `master`. The local working copy is `RoboCup2DSimulationLeague/Almanac/almanac-records/`, next to `almanac-web/`; `Almanac/` itself is a plain folder, not a repository.
