# Calliope viewer

A static page that shows one `calliope_result_v1` document (AR-D): the board, the move list with
grades and labels, an evaluation graph, and each ply's explanation. Hover an underlined part of an
explanation to see what it names on the board, each in its own position (AR-D §4): the piece, the
move, or the line, step by step. Click to pin it; `Esc` releases it.

It is one file, `index.html`, with no script or style dependencies. It needs no server and no API:
the analysis is done beforehand by `tools/explain_game`. Its only network access is the import on
the analyse panel, made when the reader asks for it.

## Look (UI-1)

Dark by default, with a light set behind the header's sun / moon button (kept in `localStorage`;
an MCP host's theme wins). Gold is the one accent; grades and labels keep their own colours as
tinted pills.

- **Fonts** sit in `viewer/fonts/` and are loaded by relative URL, so they work from `tools.serve`
  (which serves `/fonts/<name>.woff2` from that folder and nothing else) and from a local copy of
  the folder. Without them (an MCP host, a lone HTML file) the page falls back to system fonts.
  - Pretendard Variable, subset to Latin and the 2,350 KS X 1001 syllables (OFL,
    `OFL-Pretendard.txt`): the text.
  - Cormorant Garamond 600 (OFL, `OFL-CormorantGaramond.txt`): the wordmark and move titles.
  - Noto Serif KR SemiBold (OFL, `OFL-NotoSerifKR.txt`), subset to the headline's glyphs only
    (`한 판의 체스를, 한 편의 이야기로. 시작 위치`). A new serif headline needs its glyphs added:
    `pyftsubset NotoSerifKR-SemiBold.otf --text="…" --flavor=woff2 --layout-features='*'`.
- **Pieces**: the "celtic" set by Maurizio Monge (MIT, `fonts/MIT-celtic-pieces.txt`), inlined once
  in the page as `<symbol id="pc-wK">` … each holding its SVG as a data URI, and drawn by
  `<use href="#pc-…">`.
- **Home** (UI-2): a hero with 「예시 대국 보기」 (the newest finished game), the start card with two
  tabs (online import, PGN / file), the earlier games, then three features.
- **Motion** (UI-3): a moved piece glides one step at a time, evidence rings and arrows draw in,
  panels rise in once; all off under `prefers-reduced-motion`. The home page shows the example
  game's first AI-commented moment beside the headline.
- **Result** (UI-2): from 1280 px three columns (board; key moments and commentary; graph and
  moves); from 861 px two, with 「해설」 / 「기보 · 평가 흐름」 tabs; under 861 px one column.

A game opens on its first AI commentary, else on its first key moment. The **key moments** panel
lists the blunders, the mistakes, the miss / brilliant / great labels and the plies with an AI
commentary. Each move's title carries the move in Korean words ("흑 나이트가 f7의 기물을 잡음"); the
same words are the move list's tooltips. A legend of the symbols and a 「기보 읽는 법」 box sit under
the grade table (UX-2).

Each analysed move opens with one line (KO-2). A move the AI commented opens with its AI card.
Any other move opens with a code line, the first that applies:
1. The followed-line note (「진행 참고」).
2. The engine's claims in Korean (「자동 설명」).
3. What happened on the board: a capture, castling, a promotion or a check (「자동 설명」).
4. For a quiet move, its evaluation against the engine's move (「자동 설명」). In a run of three or
   more quiet moves, one line tells the whole stretch (「구간 요약」).

Against the server, a dashed block under the card adds prior data (CX-1,
`/api/games/<id>/context`), each line tagged with its source. 「오프닝」 names the opening a move
reaches, from lichess-org/chess-openings (CC0). 「테이블베이스」 marks the first endgame position of
seven pieces or fewer and each move that threw away a win or a draw, with the moves that kept it.
The tablebase is the Lichess API by default; `tools.serve --tablebase PATH` uses Syzygy files on
the machine instead, and `--tablebase off` turns it off.

Below that, a few moves have a 「국면 해설」 card (PX-D, `/api/games/<id>/positional`). It
describes the position, then how a similar position went on in a game between players rated 2000
or more, from the Lichess broadcast archive (CC BY-SA 4.0). The cited games are linked. A ◇ in
the move list marks these moves, and 「다음 국면 해설 →」 in the bar goes to the next one. The cards
are written together with the AI commentary, on its model, when the reference index exists
(`python -m tools.positional.index build`, kept at `DATA/positional/index.sqlite`, where
`DATA` = `~/.local/share/calliope`, `--data` to override; `tools.serve --positional-index PATH`
or `--no-positional`).

The engine's explanation is folded at the end of the card in Korean (「엔진 설명」), with the English
under it (「영어 원문」). The Korean is read back from `phrases_en_v1` in the page (KO-1,
`PHRASES_KO`), so the documents and the analysis cache stay as they are.

## With the analysis server (AS-D, AS2)

```sh
CALLIOPE_STOCKFISH_PATH=$HOME/opt/stockfish/stockfish PYTHONPATH=. \
  .venv/bin/python -m tools.serve --port 8765
```

The server serves this page at its root. With the API there, the page opens on an **analyse
panel**: paste a PGN (or pick a `.pgn` file), optionally a ply range, and start. The page then
shows the progress (plies done, the current move, the time left) by polling every 2 s, and the
result when it is done. `?game=<id>` reopens a job; earlier games are listed on the panel.

The panel also imports a game (UX-3). A Chess.com username lists that player's games of the last
two months, from `api.chess.com/pub`; a Lichess game link fetches that game from
`lichess.org/game/export/`. A picked game starts its analysis at once. `start-calliope.cmd` /
`start-calliope.sh` at the repository root start the server with `--open` (UX-1), which opens the
page in its own app window (Edge or Chrome with `--app`, UI-5). The page is installable: it names
`manifest.webmanifest` and the icons in `viewer/icons/` (drawn from the header's monogram), which
`tools.serve` serves with the fonts and nothing else.

Every URL the page uses is relative, so it works under a proxy's prefix: open code-server's
`/proxy/8765/` (a path without the trailing `/` is corrected by the page itself).

## Use

```sh
# 1. analyse a game (Stockfish) and write its result document
CALLIOPE_STOCKFISH_PATH=$HOME/opt/stockfish/stockfish PYTHONPATH=. \
  .venv/bin/python -m tools.explain_game game.pgn --json viewer/local/game.json

# 2a. open viewer/index.html in a browser and pick the file (or drop it on the page), or
# 2b. serve the folder and name the file in the URL
python -m http.server 8000 --directory viewer
#    → http://localhost:8000/?file=local/game.json
```

`viewer/local/` is git-ignored, so your own games stay out of the repository. On a remote machine,
forward port 8000, or download `index.html` and the JSON file and open them locally.

A page can also carry its document: a
`<script type="application/json" id="calliope-doc">…</script>` placed before the page's script is
loaded at start, so one HTML file can be shared without a JSON file beside it (escape `</` in the
JSON as `<\/`). On a phone the layout is one column, with the explanation right under the board.

Keys: `←` / `→` move through the game (or step through a pinned line), `Home` / `End`, `F` flips
the board, `Esc` closes a preview.

## AI commentary (AG3a, AG3b)

Under the ply panel, an **AI commentary** panel shows the agent's commentary of the ply, with its
propositions previewed on the board by hover and pin. It reads `ai_commentary` from a document
(`tools/explain_game --json --with-commentary DATA`) or, against the server, the commentary route,
fetched after the result and on 「해설 새로고침」.

Against `tools/serve`, when `.[agent]` is installed and `ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY`
is set (or via `--env-file`), the panel also offers **「AI 해설 생성」** (and **「해설 중단」**),
running the 3-tier Korean commentary harness directly from the local web app (`--model`,
`--cost-limit` as a stop threshold between requests, `--no-commentary`, `--allow-host`, `--open`).

Served by `tools/mcp`, the same page is the MCP App behind the agent's `show_game` tool
(`ui://calliope/viewer.html`): it talks to the host instead of the HTTP API, and 「해설 새로고침」
calls `show_game` again.

## Tests

`tests/viewer/test_viewer.py` runs the page's pure part under `node` (skipped without it). It
checks the following:
- the moves it plays (castling, en passant, promotion) against python-chess;
- every analysed ply's position against the document's FENs;
- the frames of the fork and better-move segments.

`tests/viewer/test_viewer_ko.py` checks that the Korean table pairs every key of
`phrases/en.toml` and that every phrase and corpus segment reads back in Korean. It also checks the
particles and each kind of lead on a synthetic game.
