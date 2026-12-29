# Roadmap

**Goal:** a series of Wikipedia articles recording the results of every competition of the RoboCup 2D Soccer Simulation League. The work has two stages. The first is one self-contained Markdown page per competition, modelled on the English Wikipedia article for the [1997 edition](https://en.wikipedia.org/wiki/1997_Robocup_2D_Soccer_Simulation_League), with links to its evidence at the end. The second turns those pages into Wikipedia articles. The same data also feeds the [almanac website](https://gitlab.com/rcsoccersim/almanac), which has its own roadmap.

What is already done is in [`CHANGELOG.md`](CHANGELOG.md), one section per release.

## Now

Closing the gaps in the team data. Each fact needs a saved source, ranked by `SOURCE_KINDS`.

- **Teams with no flag (about 150).** They are listed in `data/unresolved_teams.csv`. Find a source that states each team's country.
- **Team papers with no institution (20).** Their header names none: 051 2015, Avan 2003 (team and coach), Caspian 2003 (team and coach), Damavand 2023, EMPEROR 2023, HfutEngine 2008/2010/2011/2013/2015/2022 (a lab with no university named), Incredibles 2006, IraNad 2022, Kasra 2005, Nemesis 2008, Photon 2011, United 2002 (team and coach).
- **Institutions with no country (36).** No paper header states one, for example Technische Universität Berlin, Kyushu University, University of Queensland, UCLA, University of Edinburgh and Cairo University. `data/institutions.csv` has the full list (rows with an empty `country`). The institution's own website is the likely source.
- **`architecture` is empty** in `data/team_info.csv`. Filling it means reading the body of each paper, not just its header. The website's team pages show this field.
- **`base_code` is partial:** it is filled only for the papers that say what the team is built on. The rest stay empty unless another source states it.
- **A full row-by-row check of `team_info.csv` and `institutions.csv`** against each paper's header. The seed was only spot-checked.
- **Team papers that match no team in the results (22 keys).** Examples are Phoenix, SHU, Damash and Soccereus. Link a key with an alias row only after checking the year; coach-only teams have no logs and stay unlinked.
- **"Rinobot Team" in the 2026 ranking** and "Rinobot" in the 2026 matches need an alias row, if a source confirms they are the same team.

## Next

- **Stage 2: Wikipedia articles.** Turn `results/*.md` into Wikipedia articles. The first idea was pandoc (Markdown to MediaWiki). The method is still open, and so is how the flags, the bracket and the references map onto Wikipedia's templates.

## Later

- **Institution data for years with no papers**: 1997–2001 and 2024–2026. The archive has no papers for those years, so the facts need another source.
- **Year spans in `team_info.csv`.** Every row covers one year (`year_from` = `year_to`). Merge consecutive years that have the same institution.
- **Notes on replays and continuations** (`data/match_notes.csv`: `match_id, note, source`). When the same teams meet twice in one round, the file names don't say whether the second game is a replay, a continuation or a separate fixture. Mark it only when a source says so. This was planned but never made.
- **A cleaner `countries`.** It rewrites `data/teams.csv` as a whole, so a country row added by hand is lost. Hand facts belong in files no command writes.

## Not planned

- **Storing logs.** Raw `.rcg`/`.rcl` files never go into this or any repository. A match's evidence is the link to each file in the RoboCup archive.
- **Guessing.** When no saved source states a score, a country or a ranking, the page leaves it out.

## Decisions

Each decision has the date it was made. When one later changed, **Was** gives the old decision and **Now** the current one.

- **Sources** (2026-11). **Was:** the log archive, plus two official sites, robocup.org/leagues/24 and ssim.robocup.org. **Now:** the log archive, ssim.robocup.org (podium, qualified teams, countries), the league's information boards (2024–2026), the organisers' 1997 results page, the team description papers, and Wikipedia. robocup.org/leagues/24 is not used: no fact needed it.
- **Flags** (2026-11). **Was:** downloaded from Wikipedia. **Now:** from Wikimedia Commons, where Wikipedia keeps them. All are in the public domain.
- **Order of trust for team and institution facts** (2026-11-24): team site, official 2D league site, official RoboCup site (team papers and other PDFs), Wikipedia, personal communication, other web sources. This is `SOURCE_KINDS`. When sources disagree, the stronger one wins and the others stay as references. A personal communication names the channel and date, never a private address.
- **Structured data for the website** (2026-11-20). The website imports the CSVs and does not parse the Markdown pages. Every new fact (institutions, team websites, base code, architecture) goes here as a CSV with a `source` column, so all the evidence lives in one place.
- **Match evidence** (2026-11-23). **Was:** each match row would link to its own log files instead of the archive folder, with a fourth evidence kind, `listing`. **Now:** a log row keeps its folder URL in `evidence_url`, which keeps the References sections short with no new code, and the file links go in `data/match_logs.csv` (0 to 4 logs per match). The evidence kinds are `log`, `table` (1998) and `board` (1997, 2024–2026); `listing` was not needed.
- **One row per game** (2026-11-20). A match row is one simulator run with its own score. A second game between the same teams stays a separate row; the bracket merges them into one tie.
- **`match_id`** (2026-11-20): `<year>-<n>`, the row's position after a fixed sort. 534 rows have no time, so a timestamp could not be the key. The cost is that an id can shift when a re-parse adds or removes rows in that year.
- **Hand-kept team facts** (2026-11-21). `institutions.csv` and `team_info.csv` hold researched facts, so no command writes them. They were seeded from all 438 team papers of 2002–2023 by a temporary script that was not kept, so they are maintained by hand.
- **Team names that are all digits** (2026-11-23). **Was:** `key()` removed trailing digits as a year, so team `051` became `0`. **Now:** an all-digit name keeps its digits.
- **Joint teams** (2026-11-23). A team whose institutions are in two countries gets no flag from its papers. The conflict check compares the set of institutions each source names, so FC Portugal (Porto and Aveiro) is not a conflict.
- **Ratings and upsets** (2026-11-24): adapted from FIFA's men's ranking method (SUM), not FIFA's ranking itself. Every team starts at 1200; `I` is 50, or 25 in qualification (2007–2010); FIFA's rule that nobody loses points in a knockout round is kept; an undated round robin is rated once per stage. An upset is a win with an expected result below 0.25, and it is not judged in a team's first tournament. Only the website uses ratings; the pages don't show them.
- **Log statistics live here** (2026-11-21), in `data/stats/`, as generated data with evidence like the match rows. The website imports them.
- **Downloading logs** (2026-11-21). **Was:** download each log into a temporary folder and delete it once its statistics are stored. **Now:** `log_stats.py` reads each log in memory and keeps nothing. Before any statistic of a game is used, the log is checked against the match row (full time, teams, score, goals).
- **Response time in milliseconds** (asked for by the website). **Was:** measure the milliseconds between a server message and the agent's reply. **Now:** this can't be done. The message log has no wall-clock time and records only what the agents sent. Reaction is counted in cycles instead (set-piece and open-play reaction), along with missed cycles and rejected commands. Real lag would need new instrumentation of `rcssserver` at future competitions.
- **Message counts** (asked for by the website). **Was:** messages per second, per agent and averaged. **Now:** messages per cycle and per agent per cycle, plus the share sent while the clock is stopped. Cycles are the time unit the logs record.
- **Releases** (2026-11-23). **Was:** tags `data-v1` to `data-v6`. **Now:** semver tags `vX.Y.Z`. The old tags are kept because they were pushed (`data-v1`–`data-v6` = `v0.1.0`–`v0.6.0`).
- **Repository** (2026-11). **Was:** one folder, `Almanac`, then the repository `almanac-data`. **Now:** `almanac-records`, next to the website repository `almanac`.
- **Hosting** (2026-12-29). **Was:** GitLab, default branch `master`. **Now:** GitHub, `rcsoccersim/almanac-records`, default branch `main`, with the same commits and tags. The website repository stays on GitLab.
- **Licence** (2026-11): MIT for the scripts and CC BY-SA 4.0 for the data and pages, the licence Wikipedia uses.
