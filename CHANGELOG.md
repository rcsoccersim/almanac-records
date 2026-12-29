# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- A license: MIT for the scripts and CC BY-SA 4.0 for the data and pages. The saved copies of third-party sources keep their own terms, listed in `REUSE.toml`.

### Changed

- The list of teams with no verified country is now `data/unresolved_teams.csv`, one row per spelling and year, instead of `unresolved-teams.md`.
- The repository is now at `github.com/rcsoccersim/almanac-records`, with default branch `main`. It was on GitLab, with `master`. Commits and tags keep their hashes.

## [0.6.0] - 2026-11-25

### Added

- Matches from 2000 to 2023 now have statistics worked out from their game and message logs, each game checked against its match result first; the 2000 logs are listed as game logs.

## [0.5.0] - 2026-11-24

### Fixed

- The 2020 page now says the competition was cancelled.

## [0.4.0] - 2026-11-24

### Added

- Every match now has both teams' ratings, adapted from FIFA's SUM ranking, and wins against the odds are marked as upsets.

## [0.3.0] - 2026-11-24

### Changed

- Every country statement now records what kind of source it comes from, and when several sources cover the same year, the strongest one decides the team's country.

## [0.2.0] - 2026-11-24

### Changed

- `country_of` can now also return the source of the country it chose.

## [0.1.0] - 2026-11-23

### Added

- One results page for every RoboCup 2D Soccer Simulation League from 1997 to 2026, with the host, the podium, every group table followed by its matches, and a bracket that opens the knockout stage.
- The match data gives each match an id, its log files and the kind of evidence its result was read from.
- A list of every spelling of each team and the years it played, and team countries taken from team description papers.

[Unreleased]: https://github.com/rcsoccersim/almanac-records/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/rcsoccersim/almanac-records/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/rcsoccersim/almanac-records/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/rcsoccersim/almanac-records/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/rcsoccersim/almanac-records/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/rcsoccersim/almanac-records/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/rcsoccersim/almanac-records/releases/tag/v0.1.0
