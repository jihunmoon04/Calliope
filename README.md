# Calliope

Calliope is an evidence-first chess commentary engine: it explains a chess move from facts it
can prove (rules, versioned definitions, attested engine reports) and says nothing it cannot.

> **한국어 요약**: Calliope는 Stockfish 엔진 계산·등급 판정·국면 사실 확정을 Python(`facts → reasoning → results`)에서 단 한 번 결정론적으로 확정하고, LLM 에이전트(`agent`)가 서버 발급 근거 코드 위에서만 인과를 서술하도록 물리적으로 분리한 이중 트랙 체스 AI 해설 시스템입니다 (`Track A` 수 판정 + `Track B` 2,560만 국면 기반 중반 전략 해설 + `CX-1` 오프닝/테이블베이스 · 전 수 한국어 리드).

## Status

Calliope is built as composable blocks with one role each, each designed and reviewed in a
packet ([`docs/design/`](docs/design/README.md); [`docs/design/closing-record-2026-12.md`](docs/design/closing-record-2026-12.md) summarizes work from `2026-09-30` to `2026-12-03`, and [`docs/design/agent-changelog.md`](docs/design/agent-changelog.md) records subsequent changes through the final `2026-12-08` close at `e8f2c60`).

- **Same-model blind baseline (`Haiku 5.5`, 8 games / 24 moments, `judge_v2_nocite`)**: compared with the same LLM given moves alone (`49.1` wrong sentences/100, `17%` key causes, `37` ungrounded causes), Calliope (`rev. 20` citation-stripped) drops wrong sentences to **`9.1 / 100 (−81%)`**, raises key-cause explanation to **`87%`**, and eliminates ungrounded causes (`0`) and grade errors (`0`) ([baseline report](docs/design/rx-evidence/baseline-llm-2026-12.md)).
- **Cited blind benchmark & close (`judge v2`)**: `rev. 20` on 8 games (`24` moments) scores **`4.57`** wrong sentences/100, **`87%`** key causes, **`4.33 / 5`** quality (`$0.672` across 8 games). The local default commentary harness is **`rev. 24`** (inference-first cards, `83/84` starting with an inference across 2 comparison runs; [`agent-changelog.md`](docs/design/agent-changelog.md)).
- **Dual-track & context additions**: **Track B (`PX`)** positional strategy cards closed at **`v14`** (`658,008` Lichess broadcast games / `25.6M` positions; 3 blind Codex sessions on 92 cards: `10.2–14.0 / 100`; [`agent-px-design.md`](docs/design/agent-px-design.md)); **CX-1** adds `$0` opening classification (`3,865` EPDs) and `≤7`-piece Syzygy tablebases; **KO-1/2** reverse-parses all `phrases/en.toml` templates and leads into Korean without altering analysis cache keys.

| Block | Where |
| --- | --- |
| Fact engine: positions, lines and engine reports as one tree of facts | `src/calliope/facts/` |
| Reasoning: grades, labels, claims, the rendered explanation | `src/calliope/reasoning/` |
| Results: the game document `calliope_result_v1` | `src/calliope/results/` |
| Local analysis server & prior context (`CX-1` openings + Syzygy) | `src/calliope/server/`, `src/calliope/server/context.py`, `tools/serve/` |
| Agent: an MCP server for commentary agents (tools, the digest, the sentence check, stored AI commentary) | `src/calliope/agent/`, `tools/mcp/` |
| Track B (`PX`) positional card index, packet builder & writer (`v14`) | `tools/positional/`, `tools/serve/positional.py` |
| Viewer: board, evaluation, explanations; the analyse panel, Korean leads (`PHRASES_KO`), the AI commentary panel, the MCP App | `viewer/` |
| Operator tools (a game explained, curve calibration, benchmarks, reference games, definitions, performance acceptance) | `tools/` |

## Use

**Requirements:** **Python ≥ 3.12**, Stockfish 19 ([official download](https://stockfishchess.org/download/) — `stockfish.exe` on Windows or `stockfish` executable on Linux/macOS), and optionally Node.js for viewer JS unit tests.

**The web app, in one step.** After `python -m venv .venv` and `pip install -e ".[agent]"`, unpack
Stockfish 19 into a `stockfish/` folder in the repository (ignored by git; or set `CALLIOPE_STOCKFISH_PATH`). Copy [`.env.example`](.env.example) to `.env` and add `ANTHROPIC_API_KEY=…` (or `OPENROUTER_API_KEY=…`) for AI commentary. Then double-click `start-calliope.cmd`
(Windows) or run `./start-calliope.sh`. The app opens in its own window (Edge or Chrome as an app;
a browser tab when neither is found, or with `--open-mode tab`). `install-calliope-shortcut.cmd` puts
a 「Calliope」 shortcut with the app's icon on the Desktop and in the Start menu. Paste a PGN, or enter a
Chess.com username or a Lichess game link to import a game. The result opens on the game's key
moments; 「AI 해설 생성」 writes the Korean commentary (about $0.08–0.19 depending on run scope on the Claude API).

**The same, by hand (POSIX bash / sh):**

```sh
# one game, explained ply by ply, as text and as a result document
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.explain_game game.pgn --json game.json

# the analysis server and the viewer (includes AI commentary when an API key and `.[agent]` are set)
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.serve --port 8765 --open

# the MCP server for commentary agents, on stdio (needs the optional `agent` dependencies:
# pip install -e '.[agent]')
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.mcp
```

**Windows PowerShell:**

```powershell
$env:CALLIOPE_STOCKFISH_PATH="C:\path\to\stockfish.exe"; $env:PYTHONPATH="."; python -m tools.serve --port 8765 --open
```

Both `tools/explain_game` and `tools/serve` survey the played positions ahead on a second
Stockfish process by default; `--prefetch-engines 0` keeps one.

See [`viewer/README.md`](viewer/README.md).

## Tests

```sh
pip install -e ".[dev,agent]"
pytest
```

- `tests/test_package_boundaries.py` statically enforces one-way AST import rules across the 5 layers (`facts` → `reasoning` → `results` → `server` → `agent`).
- Viewer JS tests (`tests/viewer/test_viewer.py`) require `node` and skip when absent; `tests/tools/test_calibrate_curve.py` relies on Python 3.14 stdlib `compression.zstd` when run outside that runtime.

## History

The MVP implementation (schema 0.2 / 0.3) and its documents were removed; they are kept at the
tags `legacy-final` and `legacy-mvp-g0` ([`docs/README.md`](docs/README.md#history)). `main` holds the current completed state; other repository branches and `docs/design/rx-evidence/` preserve development history and reproduction bundles. [`CLAUDE.md`](CLAUDE.md) documents working conventions followed during development.

## License & Third-Party Notices

Licensed under **GPL-3.0-or-later** ([`LICENSE`](LICENSE)). See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for attributions covering `python-chess`, Stockfish, bundled OFL fonts, Celtic piece SVGs (MIT), opening EPDs (CC0 1.0), and Lichess datasets.
