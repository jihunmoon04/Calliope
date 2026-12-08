# Third-Party Notices

Calliope itself is licensed under **GPL-3.0-or-later** (see [`LICENSE`](LICENSE)). Below is the inventory of third-party software, fonts, icons, and datasets referenced or used by Calliope.

| Asset | Role | License | Bundled in Repo | Notice / Reference Location |
| --- | --- | --- | --- | --- |
| [`python-chess` (`chess`)](https://github.com/niklasf/python-chess) | Board representation, legality, PGN/EPD parsing (`src/`, `tools/`) | GPL-3.0-or-later | Dependency (`pyproject.toml`) | [`pyproject.toml`](pyproject.toml), [`LICENSE`](LICENSE) |
| [Stockfish](https://stockfishchess.org/) (v19 recommended) | External UCI chess engine subprocess for search and evaluation | GPL-3.0 | No (downloaded separately by user into `stockfish/`) | [`README.md`](README.md) |
| Pretendard Variable, Cormorant Garamond, Noto Serif KR | Web viewer UI typography (subset `.woff2`) | SIL OFL 1.1 | Yes (`viewer/fonts/`) | [`viewer/fonts/OFL-Pretendard.txt`](viewer/fonts/OFL-Pretendard.txt), [`viewer/fonts/OFL-CormorantGaramond.txt`](viewer/fonts/OFL-CormorantGaramond.txt), [`viewer/fonts/OFL-NotoSerifKR.txt`](viewer/fonts/OFL-NotoSerifKR.txt) |
| Celtic Chess Pieces (Maurizio Monge) | Inlined SVG chess piece sprites in `viewer/index.html` | MIT | Yes (inlined SVG + notice) | [`viewer/fonts/MIT-celtic-pieces.txt`](viewer/fonts/MIT-celtic-pieces.txt) |
| `lichess-org/chess-openings` (`openings.tsv`) | Deterministic opening classification (`3,865` EPDs) | CC0 1.0 | Yes (`src/calliope/server/data/`) | [`src/calliope/server/data/openings.tsv`](src/calliope/server/data/openings.tsv) (line 1 header) |
| Lichess Tournament Broadcast Archive (`database.lichess.org`) | Positional card reference index built locally by `tools/positional/` | CC BY-SA 4.0 (attributed in cards) | No (local SQLite built at runtime; not committed) | [`viewer/README.md`](viewer/README.md), [`docs/design/agent-px-design.md`](docs/design/agent-px-design.md) |
| Lichess Monthly Rated Game Dump (`database.lichess.org`) | Offline rating curve calibration statistics & `tools/refgames/` | CC0 1.0 | Derived summary JSON only | [`tools/refgames/amateur.py`](tools/refgames/amateur.py), [`tools/calibrate_curve/reports/human_lichess_2026_08_v2.json`](tools/calibrate_curve/reports/human_lichess_2026_08_v2.json) |
