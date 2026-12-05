# Calliope

Calliope is an evidence-first chess commentary engine: it explains a chess move from facts it
can prove (rules, versioned definitions, attested engine reports) and says nothing it cannot.

## Status

Calliope is built as composable blocks with one role each, each designed and reviewed in a
packet ([`docs/design/`](docs/design/README.md); start with the
[closing record](docs/design/closing-record-2026-12.md): what was built from 2026-09-30 to
2026-12-03, what was measured, and what is left open).

The commentary agent's measured state at the close is harness rev. 20 on the eight games (24
moments, a model judge). It writes 4.57 wrong sentences per 100, explains 87% of the decisive key
causes, and scores 4.33 / 5.

| Block | Where |
| --- | --- |
| Fact engine: positions, lines and engine reports as one tree of facts | `src/calliope/facts/` |
| Reasoning: grades, labels, claims, the rendered explanation | `src/calliope/reasoning/` |
| Results: the game document `calliope_result_v1` | `src/calliope/results/` |
| Local analysis server | `src/calliope/server/`, `tools/serve/` |
| Agent: an MCP server for commentary agents (tools, the digest, the sentence check, stored AI commentary) | `src/calliope/agent/`, `tools/mcp/` |
| Viewer: board, evaluation, explanations; the analyse panel, the AI commentary panel, the MCP App | `viewer/` |
| Operator tools (a game explained, curve calibration, benchmarks, definitions, the performance acceptance) | `tools/` |

## Use

**The web app, in one step.** After `python -m venv .venv` and `pip install -e ".[agent]"`, unpack
Stockfish 19 into a `stockfish` folder in the repository (or set `CALLIOPE_STOCKFISH_PATH`) and put
`ANTHROPIC_API_KEY=…` in a `.env` file for AI commentary. Then double-click `start-calliope.cmd`
(Windows) or run `./start-calliope.sh`. The app opens in its own window (Edge or Chrome as an app;
a browser tab when neither is found, or with `--open-mode tab`). `install-calliope-shortcut.cmd` puts
a 「Calliope」 shortcut with the app's icon on the Desktop and in the Start menu. Paste a PGN, or enter a
Chess.com username or a Lichess game link to import a game. The result opens on the game's key
moments; 「AI 해설 생성」 writes the Korean commentary (about $0.08–0.19 a game on the Claude API).

The same, by hand:

```sh
# one game, explained ply by ply, as text and as a result document
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.explain_game game.pgn --json game.json

# the analysis server and the viewer (includes AI commentary when an API key and `.[agent]` are set)
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.serve --port 8765 --open

# the MCP server for commentary agents, on stdio (needs the optional `agent` dependencies:
# pip install -e '.[agent]')
CALLIOPE_STOCKFISH_PATH=… PYTHONPATH=. python -m tools.mcp
```

Both `tools/explain_game` and `tools/serve` survey the played positions ahead on a second
Stockfish process by default; `--prefetch-engines 0` keeps one.

See [`viewer/README.md`](viewer/README.md).

## History

The MVP implementation (schema 0.2 / 0.3) and its documents were removed; they are kept at the
tags `legacy-final` and `legacy-mvp-g0` ([`docs/README.md`](docs/README.md#history)).
