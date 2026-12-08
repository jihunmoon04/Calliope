# PX-D: positional commentary from openings, reference games and endgame data

Status: closed at guide v14 (2026-12-08, §32). Implemented and on main. §0–§10 are rev. 2's first
draft (2026-12-06); §11–§32 record what was built, measured and changed. The current state is
summarised first; where it and the first draft differ, the current state holds.

## Current state (2026-12-08)

**What runs** (`tools/positional/`, served by `tools/serve/positional.py`):

| Part | Now | First draft | Where |
| --- | --- | --- | --- |
| Positions | every position §2's rules allow (out of book, 8+ pieces, within ±5.00), at most 150 a game | one in 8 plies, 10 a game | §19, §21 |
| References | 20 nearest games a position, given in ply order, not repeated within 8 plies; filters 1 and 2; engine games left out | 12 nearest, at most 5 | §19, §21, §22 |
| Packet | the position in the large, in Korean: phase, kings, material said apart, engine in words, pawns by wing and their symmetry, files; each reference as a computed flow (routes in first-move order, breaks, captures with captors, material before and after) | FEN, board, fact-engine lists, references' SAN | §25, §28, §29 |
| Writer | Haiku 5.5 on the server's model only, effort `low`, three positions a request, eight at a time | one position a request | §19, §21, §27 |
| Guide | `positional_ko_v14.md`: one or two sentences, the large view and the balance, a reference's plan in words without moves, no prescriptions | v1, 2–4 sentences | §25, §27, §29 |
| After the answer | no checks; malformed items dropped | the same | §4, §21 |
| Viewer | the code card's shape (`code-one`), a card at nearly every move | ◇ marks and a jump | §19 |
| Cost | about $0.05–0.07 a game | about $0.01 | §29, §31 |

**The guides and their blind reviews.** Wrong sentences in 100, Codex unless named; a pair is one
session against the version before. The same cards moved up to four points between sessions, so only
a pair compares.

| Guide | § | Wrong in 100 | What changed | On main |
| --- | --- | --- | --- | --- |
| v3 | §14, §15 | 17.7 / 14.1 (Antigravity) | positions and ideas over restated data | yes |
| v4 | §16 | 8.5 | the board's relations in the packet | yes |
| v5 | §17 | 8.5 | references' plies in detail; whose turn | yes |
| v5 on Sonnet 5.5 | §18 | 10.1 | nine times the cost; Haiku kept | — |
| v6 | §19, §20 | 15.5 | every position, one or two sentences | yes |
| v7 | §22 | 13.2 against v6's 14.2 | references' ideas first | yes |
| v8 | §23 | 6.8 against v7's 17.0 | a computed summary | yes |
| v9 | §24 (branch only) | — | not merged | no |
| v10 | §25 | 13.7 against v8's 7.3 | the large view only (strategic 32 → 79 cards) | yes |
| v11 | §26 (branch only) | — | not merged | no |
| v12 | §27 | 15.8 against v10's 18.0 | the balance in words; references without moves | yes |
| v13 | §28 | 15.1 against v12's 15.8 | the pawns' symmetry computed | yes |
| **v14** | §29, §32 | 14.0 against v13's 20.5; then 10.2 and 10.9 | the packet reworded (material, flows) | **yes, current** |
| v15 | §30 | 12.1 against v14's 10.2 | changes told together; twelve frames | no |
| v16 | §31 | 12.6 against v14's 10.9 | a reference in one sentence | no |

v8 had the fewest wrong sentences, but a third of its cards were tactical (33 of 92) and a third
strategic; the owner chose the large view from v10 on (§25). The mark of 10 wrong in 100 (§8) was met by v4, v5 and v8 only; the references' and
the prescriptions' marks were not met. §24 and §26 exist only on `agent/px-v9` and `agent/px-v11`.

**What remains** (§32): about half the wrong sentences retell a reference over several moves. Not
taken up: the reference's sentence written by code; castling rights by side (`agent/px-v16`,
6e63223); a check after the answer.

**Older code** (removed after the closing, 2026-12-08): guides v1–v13, the packets of v4–v8 (the
relations, the summary, the plies in detail, `packet.select`) and P0's `measure.py` are at the tag
`px-v14-closed`; the sections that cite them are read there (`git show px-v14-closed:<path>`).

## 0. Where it started (2026-12-06)

The commentary harness (rev. 24) explains decisions: errors, special moves and the evidence for
them. It says little about the position itself, such as its structure, its plans, or how games
like it usually go. Two pieces of data now exist that could fill that gap.

- **CX-1** (change log 2026-12-06): opening names (lichess-org/chess-openings, CC0) and tablebase
  verdicts. Both are served at `GET /api/games/<id>/context` and shown beside the moves.
- **RG-0 and RG-1**
  ([`rx-evidence/reference-games-2026-12-06.md`](rx-evidence/reference-games-2026-12-06.md)):
  the experiments searched the Lichess broadcast archive (about 1.34M games, CC BY-SA 4.0) for
  positions near the user's.
  - Club positions (1800–2200) had a close reference in 17 of 20 cases.
  - Blind raters found the nearest references usable 34–57% of the time. Random references with
    the same material scored 0–12%.
  - The 750-rated owner game had fewer close references once its material became unbalanced.

**The owner's direction (2026-12-06):**

1. The aim is to describe the current position, and how master games from similar positions went
   on ("in other master games it continued like this"). The commentary is not tied to how the
   user's own game continued.
2. A reference's fit is judged leniently, not strictly.
3. Where material has collapsed, the game is decided, and having no positional commentary is
   natural. The search is not limited to open positions, though.
4. The data is the commentary's basis. No evidence system like the harness's (claims, frame
   check, judge) is built around it.
5. It is a separate harness, not a change to the current one.

## 1. What it writes

A **position card** (「국면 해설」) for selected positions of a game (§2). Each card is 2–4
Korean sentences, written in this order:

1. **The position now.** Its character, from the data in §4: the structure, the kings, the
   material, the engine's verdict, and the opening name while the game is in book.
2. **Similar games.** For example: "In Kramnik – Giri, 2023, from a similar position, White played
   c4–c5 and then put a knight on d6." The players, the year and the moves come from the cited
   reference. The sentence is in the past tense, about that game.
3. **Optionally, what that suggests here**, as a possibility: "The same c5 break is an idea in
   this position too." It is never a prescription and never a verdict.

It does **not**:
- name or judge the user's next move, or any later move of the game;
- grade a move or name a mistake. That is the harness's job.
- cite a game it was not given, or a move not in its packet.

The game's later moves are left out of the packet entirely (§4), so point 1 of the owner's
direction holds by construction, not by instruction.

## 2. Which positions

A position is the board after a ply, the one the viewer shows at that ply. The rules, applied by
code in ply order:

| Rule | Value | Why |
| --- | --- | --- |
| The game has left its opening book | after the last ply CX-1 names | Before it, the opening name says what there is to say. The first card comes at the first ply out of book. |
| Enough material on the board | 8 pieces or more, kings included | Below that, CX-1's tablebase lines speak. |
| Not decided | the engine's evaluation within ±5.00, no forced mate | Owner point 3. The bound is lenient; RG-1's "open" bound (±2.00 and material within a pawn) is not used. |
| A reference exists | at least one candidate after §3's filters | Without one, the card would be the position part alone. That is allowed only for the first out-of-book card. |
| Spacing | at least 8 plies after the previous card | A card at every move would repeat itself. |
| Per game | at most 10 cards | This bounds the cost and the reading. |

Among the plies that pass, a card goes to the one with the nearest reference in each 8-ply
window. Ties go to the earlier ply. The selection is code, logged with each candidate's distance,
and needs no model.

## 3. Reference games

### 3.1 The index

The archive is scanned once into an index; a query does not rescan the PGNs (RG-1's scan took
10–15 minutes on 14 processes).

- **Source:** the Lichess broadcast archive in the data directory
  (`~/.local/share/calliope/refgames/`). It is fetched by `tools/refgames/fetch.py`, kept outside
  the repository and never redistributed.
- **What is indexed:** every game with a result and no custom start. From each game, plies 12–200.
  The ply bounds and the per-game filter are as in RG-1.
- **The rating floor:** both players rated 2000 or more by default (§10, Q1). Each reference's
  ratings are shown.
- **The key:** the side to move and the material signature (the count of each piece type per
  colour), as in RG-0 and RG-1.
- **The stored record for each position:**
  - the game's number;
  - the ply;
  - the pawn bitboards;
  - the king squares;
  - the other pieces' squares by type.

  The headers and moves are stored once a game, apart from the positions.
- **Size:** about 100M positions unsampled. P0 (§9) measures the size and keeps it within about
  5 GB. Two ways down, if needed:
  - sample every second move of each side; one position a game survives sampling;
  - raise the rating floor.
- **Storage:** SQLite (standard library), one table per material signature, with an index on a
  hash of the pawn structure for the first stage of a query. No new dependency. Within a material
  signature, distances are computed in Python; P0 checks that a query takes at most 5 s.
- **Identity:** a digest of the archive's file list, the floor and the index format. A stored card
  records it (§5).

### 3.2 Matching

- **Distance:** as in RG-1.
  - 2 × each differing pawn square, with central files counting 1.5.
  - Plus each king's Chebyshev distance, with +3 when a king is on the other wing.
  - Plus 0.5 × each differing square of the other pieces.
- **Lenient material** (owner point 2): when the exact signature gives fewer than 5 candidate
  games, signatures that differ by one pawn are searched too, at +4 to the distance. Another
  minor piece in place of one (a bishop for a knight) is searched at +3.
  - Low-rated games reach material that master games rarely do. RG-0 saw this from ply 25 of the
    owner's game. This relaxation is aimed there.
  - P0 measures how far it lifts coverage.
- **One position a game:** each game's nearest position to the query, as in RG-1.
- **Candidates:** the 12 nearest games.

### 3.3 Filters (lenient)

RG-1's engine gate is dropped: a reference no longer needs a move that is sound in the user's
position. The writer judges fit (§4), with the code's list of differences at hand. Three filters
remain, all by code:

1. **The reference side does not blunder in what is shown.** Its moves over the next 10 plies of
   the reference game are checked with the engine (depth 12). A move losing 200 cp or more drops
   the game. Antigravity's second reason for "no" in RG-1 was exactly this.
2. **Not a shared line:** when two candidates have identical moves up to the matched ply, only
   the higher rated is kept. RG-0's addendum saw such shared theory lines.
3. **At most 5 references** go to the writer: the nearest after filters 1 and 2.

The engine check costs about 5 references × 5 moves at depth 12 for each card, a few seconds on
the server's engine. No API cost.

## 4. The writer

One request a position, four at a time, to the model chosen for the game (Haiku 5.5 by default,
through the Claude API client the harness already uses). Each answer is capped at 4k tokens. No
tools. The answer is JSON. Rev. 2 had one request a game; in P1 that answer repeated itself up to
its 16k-token limit (§12).

**The packet** (built by code, one section per selected position):

- **The position:**
  - its FEN, an ASCII board, the side to move and the move number;
  - the move that led to it (SAN). Nothing after it is included.
- **The engine:** the stored analysis's evaluation of the position and its best move (from
  `result.json`).
- **The structure, from the fact engine:**
  - `pawns_v1`: isolated, doubled, passed and backward pawns; islands; file states;
  - `king_zone_v1`: the pawn shield and the open files near each king;
  - the material balance.
- **CX-1:** the opening name if it is the last named one. Within 8 plies of the book's end it is
  framed as "left the book after…". Tablebase marks never apply here, since cards need 8 or more
  pieces.
- **References**, labelled R1–R5. For each:
  - the players with their titles and ratings, the event, the year and the result;
  - its FEN and board;
  - **the differences from the query**, by code: pawns on other squares, pieces on other squares,
    king squares, castling rights;
  - the 10 plies that followed, in SAN;
  - its link (`GameURL`).

  The differences address the main reason RG-1's raters rejected a reference: its plan rested on
  a placement the query lacks.

**The guide** (`prompts/positional_ko_v1.md`, with the glossary `glossary_ko_v1.json`):
- §1's order and its three "does not" points;
- the reference part in the past tense, naming the game;
- "can" or "is an idea" for anything carried over to this position;
- cite a reference only when the differences do not break its idea; otherwise leave it out;
- when no reference fits, write the position part only, or skip the position with a reason.

**The answer:** for each position, one of:
- `{"ply": n, "text": "...", "cites": ["R2"]}`, with `cites` possibly empty;
- `{"ply": n, "skip": "reason"}`.

**No checks after the answer** (the owner, rev. 2: the first draft writes freely). Every answered
card is stored as written. There is no retry. Only an answer that is not valid JSON, or names a ply
it was not given, is dropped, because nothing can be stored from it.

**What is still recorded.** Code still records three facts with each card, for P3 to measure.
None of them holds, changes or drops a card. They are:
- `cites` labels that are not the position's references;
- SAN moves in `text` that are not in that position's packet;
- player names in `text` that belong to no cited reference.

The baseline study is why: a plain model with the moves alone wrote 49 wrong sentences in 100.
If P3 finds invented games or moves, checks can come back as a later revision.

**Cost** (Haiku 5.5, ≤100k tier): a packet of about 3k tokens a position. Ten positions come to
about 30k tokens in, written to the cache once, plus about 3k out. That is about $0.01 a game. On
Sonnet 5.5 it is about 20 times that. P1 measured $0.012–0.014 a game, with nine requests and
45k tokens in and 17k out (§12).

## 5. Storage and serving

- **Storage:** `games/<id>/positional.json`, beside CX-1's `context.json`. It holds:
  - `version`;
  - `identity`: the index's identity, the guide's version and the model;
  - the selection log;
  - the cards, each with its ply, its text, its references (players, event, year, result, link)
    and its cites.

  A card is kept while its identity matches.
- **Routes:**
  - `GET /api/games/<id>/positional` returns the stored cards, or `{"state": "none"}`.
  - `POST /api/games/<id>/positional/job` starts a run.
  - The run is a job of its own, one at a time per game, with the model the user chose for the
    commentary (UI-4).
- **When it runs:** in parallel with the AI commentary (Q3). It starts when the commentary
  starts and does not wait for it. It can also be started alone. Its cards appear when it ends.
  - The two runs share nothing but the stored analysis.
  - The server's busy state (UI-6) counts both runs.

## 6. The viewer

- **The card:** 「국면 해설」 sits in the panel after the commentary card and the CX-1 lines,
  before 「엔진 설명」. It is the same place on every move it appears (UI-7).
  - Reference names link to their games (opening in a new tab).
  - The card's footer credits the source: 「참고 대국: Lichess 대회 중계(CC BY-SA 4.0)」.
- **Moves without a card** show nothing; the rows above them do not move.
- **The move list** marks plies that have a card with a small dot. 「다음 국면 해설 →」 jumps to
  the next one.
- **The reference board.** A button 「참고 국면 보기」 shows the reference position on the
  board until it is pressed again. This is in P2 only if it fits; otherwise it comes later.

## 7. Package placement

The harness is code under `tools/` and writes only its JSON file. This follows how
`tools/serve/commentary.py` runs the current harness:
- `tools/positional/`: the index build, the queries, the selection, the packet, the writer and
  the checks. `tools/refgames/` stays as the experiment's record.

The server only stores and serves the file (`calliope.server`, like `context.py`). No new
`src/calliope/` package, so `tests/test_package_boundaries.py` is unchanged.

## 8. Measuring it

Judge v2 does not apply: it needs key causes and evidence handles. The measure is a blind review,
as in RG-1:

- **Games:**
  - the owner's latest game;
  - two club games (1800–2200, held out of the index by their headers);
  - one 600–1200 game from the Lichess dump.
- **Raters:** Codex and Antigravity, each alone. For each card, with its position, they answer:
  1. Is any sentence about the position wrong (a pawn, a file, a king, a verdict)? Does any
     sentence name a game or a move that is not in the packet? Each is named. The code's record
     (§4) is compared with the raters' findings.
  2. Is each cited reference a fair illustration here: yes, weak or no?
  3. Does the card read as commentary on the user's own continuation, or as a prescription? Yes
     or no.
- **Pass mark** for rev. 1:
  - at most 10 wrong sentences in 100;
  - at least half the cited references rated yes by at least one rater;
  - no card judged as a prescription by both raters.

This review costs no API (subscription sessions). The writer's runs are the only API cost (§4).

The current harness is untouched, so a change here has a change-log entry, its tests and "No
score row" until PX has rows of its own (P3).

## 9. Order

Each step adds a change-log entry. The owner's word starts each step.

1. **P0, the index and retrieval (no API cost):**
   - `tools/positional/index.py`: build the index (§3.1) and record its size, build time and the
     share of positions kept;
   - the query, the lenient material (§3.2) and the filters (§3.3);
   - measured on RG-1's 41 queries: candidates per query, distances, coverage with and without
     the lenient material, and query time.

   Tests: matching and distance on hand-made boards, the material relaxation, one position a
   game, the shared-line filter, and the index round trip on a small PGN.
2. **P1, the selection, the packet and the writer:**
   - §2's rules, §4's packet, guide and the recorded facts;
   - run on the owner's game, with the cost stated first.

   Tests: the selection rules on a synthetic game; the packet holds no later move; the recorded
   facts on a hand-made answer, with the card kept; an invalid answer; a skipped position.
3. **P2, serving and the viewer:** §5 and §6, run from the app.

   Tests: the route, the identity's invalidation, and the viewer's card, dot and jump
   (`tests/viewer`).
4. **P3, the blind review** (§8), and its record in `rx-evidence/`.

## 10. Questions for the owner

Answered 2026-12-06. Rev. 1's recommendation was taken for each question except Q3 and Q4.

| # | Question | Answer |
| --- | --- | --- |
| Q1 | Rating floor of reference games | Both players 2000+. P0 reports coverage at 1800, 2000 and 2200. |
| Q2 | How often a card appears | §2: from the first out-of-book ply, at most one in 8 plies, 10 a game. |
| Q3 | When it runs | In parallel with the AI commentary, on the same model. It can also be started alone (§5). |
| Q4 | Rev. 1's three string checks after the answer | None for the first draft: no checks or constraints after the answer. The facts are recorded for P3 only (§4). |
| Q5 | How lenient the material match is | §3.2: one pawn or one minor-piece swap, only when exact matching finds under 5 games. |
| Q6 | When this design is reviewed | Not before P0, which only measures. Before P2, the first step the app shows. |

## 11. P0 measured (2026-12-06)

`tools/positional/index.py`, `filters.py` and `measure.py`; the index and the numbers are kept
outside the repository (`~/.local/share/calliope/positional/`: `index.sqlite`, `build.json`,
`measure-p0.json`).

**The index.** The whole broadcast archive (83 monthly files):
- **Kept:** 658,008 of 1,335,880 games, those with both players rated 1800 or more. The record
  was also complete: a game whose movetext has an illegal move is left out.
- **Size:** 25.6M positions and 3.45 GB.
- **Build:** 9 min 10 s on 14 processes, plus 48 s for the indexes.

The first estimate was about 10 GB unsampled. Two changes brought it to about a third:
- the other pieces' squares are packed as a byte each, not bitboards;
- every second move of each side is kept (§3.1).

**The queries.** RG-1's 41 positions, the query games' own records left out. A card needs eight
or more pieces (§2). That leaves:
- all 20 club positions;
- 11 of the owner's 21. The other ten are endgames of seven pieces or fewer.

| Floor | Club: with a game within 20 | Club: median nearest | Owner (≥8 pieces): within 20 | Owner: median nearest | Slowest query |
| --- | --- | --- | --- | --- | --- |
| 1800 | 15 of 20 | 17.5 | 5 of 11 | 21 | 3.6 s |
| 2000 | 14 of 20 | 19.0 | 5 of 11 | 21 | 1.6 s |
| 2200 | 12 of 20 | 19.5 | 5 of 11 | 21 | 1.3 s |
| RG-1 (all ratings, every ply) | | 16.5 | | 16 | 10–15 min a scan |

- **Every position had candidates at every floor.** At 2000, each had five references for the
  writer after filter 1.
- **The floor costs little.** From 1800 to 2200, two club positions lose their close reference.
  Q1's 2000 stays.
- **The gap to RG-1 is mostly the floor.**
  - 22 of the 27 positions where RG-1's nearest reference was nearer had that reference in a game
    under 1800 or unrated.
  - 5 were the sampled plies, with gaps of 1 to 6.
- **Lenient material (§3.2) was used once.** Ply 74 of the owner's game had 3 games of the exact
  material. Its nearest lenient reference was 28 against 29 exact. On these queries the whole
  archive had the exact material almost everywhere. RG-0's lack came from 94k games, not from the
  material.
- **Filter 1 dropped 30 of 235 references checked** (13%), with losses of 202 to 908 cp, for
  example a reference's 5...h6 losing 908. The whole engine pass for 41 queries took about a
  minute (depth 12).
- **A fix during P0.** The first version stopped at 12 games found through the pawn stages, and
  missed nearer games in small materials. A material of at most 300k positions is now read whole.
  Only six materials are larger, all full-board openings.

**Reading.** The index serves the app's speed (seconds, not minutes) at a small cost in distance.
Coverage of the positions a card needs:
- club: 14 of 20 within 20;
- the owner's game: 5 of 11.

The owner's quiet middlegame (plies 26–74) is where references are far (21–36). Per owner point 2
and §2, the writer gets them anyway and judges their fit. P1 shows whether it writes anything
useful from them.

## 12. P1 run (2026-12-06)

`tools/positional/packet.py` (§2 and §4: the selection and the packet), `writer.py` (the requests,
the cards, the recorded facts, `positional.json`) and the guide
`tools/positional/prompts/positional_ko_v2.md`. Run on the owner's latest game (Labadi5 733 –
moorumuru 754, 175 plies). The runs are kept as `run-own-v1.json` and `run-own-v2.json` beside the
index.

**The selection.**
- **Nine positions:** plies 7, 15, 23, 36, 50, 59, 73, 81 and 89.
- **Ply 7** is the first out of book: CX-1 names the opening up to ply 6.
- **Left out:** plies where White stood more than five pawns down (around ply 30) and the
  endgame of seven pieces or fewer from ply 91.
- **References:** filter 1 dropped 0–2 references at a position, and each kept five.
- **The packet:** 50k characters, about 5k tokens a position.

**The runs**, all on Haiku 5.5:

| Run | Guide | Requests | Cards citing a reference | Cost | Seconds |
| --- | --- | --- | --- | --- | --- |
| 1 | v1 (cite only when the differences do not break the idea) | one a game | 2 of 9 | $0.0065 | 45 |
| 2 | v2 (lenient: always cite the most useful one, name the differences) | one a game | none stored: the answer repeated itself up to 16k tokens | $0.012 | 92 |
| 3 | v2 | one a position | 9 of 9 | $0.012 | 47 |
| 4 | v2, labels and missing years forbidden in the text | one a position | 9 of 9 | $0.014 | 51 |

**What the cards are like** (run 4, kept in the game's `positional.json`).
- **Shape:** about five sentences and 420 characters a card. Each card does three things:
  - names the position's main features (isolated pawns, passed pawns, half-open files, the
    kings);
  - introduces one reference with its players, event or year and the moves that followed;
  - says what differs and what idea might still apply.
- **An example, ply 7:** 「2023년 Suleymanli–Mamedyarov 대국(9th Gashimov Memorial)의 비슷한 국면에서
  흑은 7...Nc6으로 나이트를 먼저 전개했고, 이어서 8.h3 Be6 9.Qb5 O-O-O 10.Qxa5 Nxa5로 퀸 교환이
  이루어졌습니다.」
- **Faults that stand, as the owner's rev. 2 asks.** P3 counts them.
  - **Labels:** a label appears in the text in 2 cards ("R3(Baumann–Vladov)", "대국(R1)"), though
    the guide forbids it.
  - **Years:** a year the packet did not give, in 2 cards ("2023년이 아닌 연도 미상", "2022~2023년대").
    That game's PGN has no date.
  - **The recorded facts:** one move outside the packet, "Nc3" (a placement read as a move).
    No unknown label, no uncited player.
  - **Length:** the cards are longer than §1's 2–4 sentences.

Tests: `tests/tools/test_positional_writer.py` (6):
- the book's end and the decided bound;
- the spacing, the nearest in a window and the cap;
- no later move in the packet;
- the recorded facts;
- fenced and bare answers;
- a written card kept as written, a skip and a broken answer logged, through a scripted client.

With the index's 8 and the package boundaries, 26 passed.

## 13. P2: serving and the viewer (2026-12-06)

**The server.**
- `GET /api/games/<id>/positional` gives the kept cards and their run's state. The state is one
  of `none`, `queued`, `running`, `done` or `failed`.
- `POST` to the same route starts a run alone. It takes an optional `model`; `force` writes the
  cards again even when the kept ones are current.
- `start_commentary` starts the cards beside the commentary, on the commentary's model (Q3).
- `busy()` counts both runs.

**The runner.** `tools/serve/positional.py`, `PositionalJobs`:
- one worker, a game at a time;
- each run uses the index, the engine (filter 1) and the model's client: the Claude API, or
  OpenRouter for other models;
- a game's cards are current when their index, guide and model match. Current cards are not
  written again unless forced;
- with no index, the runner is off and gives a reason.

`tools.serve` gained `--positional-index` and `--no-positional`.

**The viewer.**
- **The card:** 「국면 해설」 sits after the card and the CX-1 lines. The text is escaped. Only the
  cited references are listed, each linked when its link is `https`, with the source line.
- **The move list:** a ◇ marks the moves that have a card.
- **The bar:** 「다음 국면 해설 →」 goes to the next one.
- **While a run is queued or running,** the bar says 「국면 해설 작성 중…」 and the route is read
  again every 4 s.
- **Not done:** §6's 「참고 국면 보기」 (the reference's board). The stored cards keep each
  reference's ply but not its position. It comes later.

**Checked** on a server on another port with the owner's game, whose P1 cards are kept:
- the card at ply 7 under the code card and the opening line;
- the reference linked, and the ◇ marks;
- the jump button.

Tests (16):
- `tests/server/test_positional_route.py` (5): the runner writes once and again when forced or on
  another model; a failed run; no index; the route without a runner; the cards starting with the
  commentary on its model, the analysis first, `force`'s type, and `busy`;
- `tests/viewer/test_viewer_positional.py` (2): the cited references only, escaping, a link that is
  not `https`, and the plies in order.

With `tests/viewer`, `tests/server`, the launcher, the positional tools and the package boundaries:
303 passed, 1 skipped.

## 14. Guide v3: positions and ideas over restated data (2026-12-06)

The owner asked, by the prompt alone, for fewer sentences that restate the data ("엔진은 백이 약
0.7폰 앞선다고 봅니다"). They asked for more on what the position means and on the reference's idea.
`positional_ko_v3.md` does this:
- it says that the numbers, counts and castling rights are already on the screen;
- it asks what is at stake (a target, a file, a piece's square, a king's cover, a passed pawn's
  road), and what the reference was after, with one or two key moves instead of its ten;
- it lists sentences to avoid, with examples, and allows the engine's verdict only when it shapes
  the position, without a number;
- it forbids labels in the text more firmly (the reader cannot see them), and English chess words;
- it asks for agreement between `cites` and the text, and at most 600 characters a card.

Three runs on the owner's game cost $0.050 in all; the guide changed between them.

| Run | Change | Cards | Labels in the text | Cut at the limit |
| --- | --- | --- | --- | --- |
| 5 | v3 as first written | 9 | in 5 cards | 0 |
| 6 | labels, `cites` and English words | 8 | none | 1 (ply 50, at 4k tokens) |
| 7 | 600 characters, one paragraph | 9 | none | 0 |

Run 7 is kept in the game's `positional.json` and as `run-own-v3.json`. Its cards are 350–525
characters long.
- **Engine verdicts:** they appear only as "흑이 분명히 편한 국면" at plies 23 and 89, where Black
  stands well.
- **The rest reads the position and the reference's plan,** for example ply 59: 「Cheparinov–Adhiban
  대국에서 흑은 룩을 c3까지 끌어와 c파일 쪽 활동을 살린 뒤, b5와 a5로 퀸사이드 폰을 전진시켜 백의
  방어 자원을 묶었습니다.」
- **The recorded facts:** five moves outside the packet, all placements read as moves (Nc3, Bc1,
  Bf5, Bb2, Qg4).

The guide's identity changed, so the cards are written again the next time the commentary runs.

## 15. P3: the blind review (2026-12-06)

**The cards.** All were written by guide v3 on Haiku 5.5: 29 cards and 192 sentences from four
games.

| Game | Cards |
| --- | --- |
| The owner's (733–754, chess.com) | 9 |
| Club 1: Chmiel–Krych (2169–1830, August 2026 broadcast, 98 plies) | 7 |
| Club 2: Puerto Fernandez–Krauchi Romero (1972–2176, 111 plies) | 8 |
| A Lichess 10-minute game: SrrHaaland–Akaiii04 (1063–1090, 100 plies) | 5 |

- The club games are in the index. The writer now leaves out a game's own record, matched by its
  players and date.
- The three new games cost $0.037. The analysis took 2 min 44 s on a server on another port.

**The review.**
- `tools/positional/review.py packet` shuffled the cards across the games and numbered their
  sentences. It showed each card with the packet its writer read, its references found again in
  the index as the card kept them.
- Codex (GPT-6.2-Sol) and Antigravity each rated every card alone:
  - each wrong sentence, as `board` or `invented`;
  - each cited reference as yes, weak or no;
  - whether the card reads as a prescription.
- The key, the packet and the ratings are kept beside the index (`p3-*`, `ratings-*.json`).
  `review.py score` counted them.

| | Codex | Antigravity | Both | Either |
| --- | --- | --- | --- | --- |
| Wrong sentences (of 192) | 34 | 27 | 23 | 38 |
| Per 100 | 17.7 | 14.1 | 12.0 | 19.8 |
| Of them invented | 0 | 0 | | |
| Cited references (30): yes / weak / no | 18 / 11 / 1 | 12 / 11 / 7 | 10 yes | 20 yes |
| Cards read as a prescription | 3 | 3 | 1 (C05) | 5 |

| Game | Sentences | Wrong, Codex | Wrong, Antigravity | Wrong, both |
| --- | --- | --- | --- | --- |
| Owner | 56 | 5 | 5 | 4 |
| Club 1 | 43 | 8 | 6 | 5 |
| Club 2 | 59 | 16 | 11 | 9 |
| Amateur | 34 | 5 | 5 | 5 |

**Against the pass mark (§8):**

| Criterion | Result |
| --- | --- |
| At most 10 wrong sentences in 100 | fails: 17.7 and 14.1 |
| Half the cited references rated yes by at least one rater | passes: 20 of 30 |
| No card read as a prescription by both raters | fails: one card, C05: "백은 킹을 서둘러 끌어와야 합니다" |

**What was wrong.**
- **No invented games, moves or players.** Every error was a misreading of a board.
- **Which piece attacks or defends what (the commonest):**
  - "c3가 d4와 e4를 받친다": it holds d4 only;
  - "e2 나이트를 지킬 기물이 없다": the queen on g4 holds it;
  - "b5 폰은 받쳐지지 않는다": the bishop on c4 holds it.
- **Moves that cannot be played or make no sense:**
  - Kd2 onto a square the c3 pawn attacks;
  - "...d5" for a side without a d-pawn;
  - "Nc6" for a knight already on c6.
- **A reference's board or moves misdescribed,** such as a g-file called open with pawns on g2
  and g5.
- **Terms used loosely** (5–6 of Codex's 34): a half-open file called open, a passed pawn called
  one that "could become" passed.
- **The packet gives a board and a FEN, but no relations.** The model computes attacks and
  defences itself and often gets them wrong. Guide v3, which asks for what is at stake, invites
  more of this.
- **The prescription flags:**
  - one "해야 합니다";
  - cards that comment on the engine's best move in the position (Rbc8, Kh2), which reads as
    advice on the player's next move.

**Reading.**
- **The references are the strong part.** Two thirds of the cited references were judged a fair
  illustration by at least one rater, and none was invented.
- **The description of the position is the weak part.** Two changes would address it:
  1. **Facts in the packet.** The fact engine already computes each square's attackers
     (`squares_v1`, `king_zone_v1`). The packet would list:
     - the pieces that are attacked and how often they are defended;
     - the hanging pieces;
     - the king's legal squares.

     The guide would say that relations not listed are not stated. This is a packet change; the
     owner's rev. 2 rule (no checks after the answer) still holds.
  2. **No next-move advice.**
     - Leave the engine's best move out of the packet, or forbid commenting on it.
     - Add "해야" to the sentences to avoid.
- Either is a new guide or packet revision, and its own run and review. The owner decides.

## 16. Guide v4 and the board's relations; the second review (2026-12-06)

The owner, after P3, asked for two things:
- the packet strengthened with the relations the model misread;
- the guide steered from concrete moves towards strategy and piece activity. A sentence such as
  "if the knight reaches d5 its activity grows" can be true where "the knight should go to d5" may
  be an impossible move. The master games' own moves stay as the citable moves.

**The packet** (`packet.relations`, computed with python-chess):
- every piece or pawn under attack, with its attackers and defenders (geometric);
- the pieces and pawns that nothing defends, and those pinned to their king;
- each piece's reach (the squares it attacks or can enter);
- the kings' squares: legal for the side to move, unattacked for the other;
- a check.

The engine's best move is no longer in the packet. Comments on it read as advice on the next
move in P3.

**Guide v4** (`positional_ko_v4.md`):
- the position in terms of strategy and activity;
- in this position, plans and squares ("if the knight takes d5…"), never a move to play;
- moves only as the reference games played them;
- attacks, defences and king squares only as the relations list them;
- "open" and "half-open" defined;
- "해야", "필요하다" among the sentences to avoid.

**The run.** The same four games, nine, seven, eight and five cards (29), cost $0.053.
- No label in the text.
- Cards are 375–569 characters long.
- The cards lean on the relations: "c3 나이트는 … 핀되어 있고 b2 폰 하나로만 지켜진다", "백 룩은 g3에서
  닿는 칸이 1개뿐이라 방어에 묶여 있다".
- They write plans as conditions: "나이트가 d5를 차지하면 백 기물의 활동성이 한층 커진다".
- They sometimes repeat the reach counts.

**The second review.**
- Codex (GPT-6.2-Sol) rated the shuffled cards blind, in a new session (packet `p3b-*`, ratings
  `ratings-v4-codex.json`).
- The owner stopped the Antigravity rater, so the marks that count two raters are read on Codex's
  alone.

| Codex | v3 (§15) | v4 |
| --- | --- | --- |
| Sentences | 192 | 199 |
| Wrong | 34 | 17 |
| Per 100 | 17.7 | 8.5 |
| Invented | 0 | 0 |
| Cited references yes / weak / no | 18 / 11 / 1 | 16 / 12 / 1 |
| Cards read as a prescription | 3 | 2 |

| Game | v4 sentences | Wrong |
| --- | --- | --- |
| Owner | 61 | 6 |
| Club 1 | 45 | 3 |
| Club 2 | 53 | 5 |
| Amateur | 40 | 3 |

**Against §8's marks, on one rater:**
- **Wrong sentences:** 8.5 in 100, within 10.
- **References:** 16 of 29 rated yes, more than half.
- **Prescription:** 2 cards, where the two-rater mark could not be applied:
  - C14: "무엇이 먼저인지를 따져야 합니다" while in check;
  - C21: a rook attacked "물러나지 않으면 손해" when the opponent is to move.

**What remains wrong.**
- **Misread reference games (10 of 17).** These describe the reference games, which the relations
  do not cover:
  - a move order ("13...Re8 … 13...Nb6", where 14.Rab1 came between);
  - a piece's square when a move was played (the bishop still on f6 at 16...Qc5);
  - a retreat that was an advance (Bd2 from e1);
  - "c3 supports d5";
  - a game's end that the ten plies do not show.
- **Whose turn it is (3).** Advice framed for the side not to move: the rook "must leave" when the
  opponent takes it next; a choice while in check.
- **The query's board (4).** A queen said to hold the whole c-file; a king's "way out" that the
  relations do not give.

**Reading.**
- The relations halved the wrong sentences.
- The remaining errors are mostly in retelling the references' ten plies.
- Two further packet changes, both cheap, would cover the next part:
  - write each reference's plies with the moving piece's square (for example "16...Qc5 (queen
    d8→c5)") and the board after them;
  - say who is to move in the relations' header and in the guide's rules on threats.
- They are left to the owner.

## 17. Guide v5: the references' plies in detail, whose turn it is; the third review (2026-12-06)

The owner asked for both changes §16 proposed.

**The packet** (`packet.line_detailed`, `packet.relations`):
- **The reference's plies.** Each is written on its own line with the piece that moved, its
  squares, what it took, castling and promotion: "7...Bxc4 (Black bishop e6→c4, takes the
  knight)". The board after the plies follows them.
- **What comes after.** A line says whether the game went on after them, with nothing shown, or
  ended there.
- **Whose turn.** The relations open with who is to move: that side moves first, and an attacked
  piece of the other side can be taken before it moves.

**Guide v5** (`positional_ko_v5.md`) adds to v4:
- a reference's moves, order and pieces exactly as listed;
- "물러났다" or "받쳤다" only when the squares agree;
- nothing after the shown plies;
- no choice written for the side not to move, and none but escaping for a side in check.

**The run.** The same four games, 29 cards, cost $0.062.
- One label in the text.
- 254–717 characters a card; one is over the 600 the guide asks for.

**The third review.** Codex (GPT-6.2-Sol) rated the cards blind in a new session (`p3c-*`,
`ratings-v5-codex.json`).

| Codex | v3 | v4 | v5 |
| --- | --- | --- | --- |
| Sentences | 192 | 199 | 211 |
| Wrong | 34 | 17 | 18 |
| Per 100 | 17.7 | 8.5 | 8.5 |
| Invented | 0 | 0 | 0 |
| References yes / weak / no | 18 / 11 / 1 | 16 / 12 / 1 | 17 / 11 / 1 |
| Cards read as a prescription | 3 | 2 | 2 |

**What changed, and what did not.**
- **The rate stayed at 8.5.** The kinds shifted.
- **Gone:**
  - the turn errors of v4 (a rook said to have a choice when the opponent takes it next; a choice
    while in check);
  - most mis-ordered moves.
- **Still there:**
  - **readings beyond the given squares.** "c3 supports d5" again; a pair of pawns called passed
    while a pawn on a2 stops them;
  - **file occupancy:** the d-file called unoccupied with a white rook on d1, as the relations do
    not list a file's rooks;
  - **counts:** "the same number of pawns" with two against three;
  - **a pawn break** onto a square the opponent's pawn holds ("e4-e5" with a black pawn on e5);
  - **a few judgements Codex weighs as wrong,** such as "15.Nf1로 물러나야 했다" where other moves were
    possible.
- **Prescription.** Both flagged cards state what Black will do first, castling and development.
  They predict; they do not order.

**Reading.**
- The second packet change kept v4's level and removed one kind of error. It did not lower the
  count further: with Haiku 5.5, about 8–9 sentences in 100 misread something.
- The remaining errors are inferences the packet does not settle: a file's occupants, which
  squares a pawn covers, whether a pawn is passed in a reference, counts.
- Three ways on, for the owner:
  1. Keep v5 as it stands; it is within the mark on one rater.
  2. Add the last facts to the packet: each file's rooks and queens, the passed pawns of each
     reference's board, and the pawn counts.
  3. Write with Sonnet 5.5. That is about 20 times the cost, about $0.3 a game, and needs its own
     review.

## 18. Sonnet 5.5 as the writer (2026-12-06)

The owner asked for the same four games written with Sonnet 5.5, guide v5 and the same packets.

**The run.**
- **Cards:** 29, with no label in the text, 372–572 characters each.
- **Cost:** $0.582, $0.10–0.21 a game (Haiku 5.5: $0.062).
- **Time:** 64–105 s a game.
- **Kept as:** the Haiku cards as `p3-v5-haiku-*.json` and the Sonnet cards as
  `p3-v5-sonnet-*.json`, beside the index.

**The review.** Codex (GPT-6.2-Sol), blind, in a new session (`p3d-*`,
`ratings-v5-sonnet-codex.json`).

| Codex | Haiku v5 | Sonnet v5 |
| --- | --- | --- |
| Sentences | 211 | 189 |
| Wrong | 18 | 19 |
| Per 100 | 8.5 | 10.1 |
| Invented | 0 | 0 |
| References yes / weak / no | 17 / 11 / 1 | 19 / 11 / 0 |
| Cards read as a prescription | 2 | 4 |

**Reading.**
- **Accuracy did not improve.** Sonnet's wrong sentences are the same kinds as Haiku's:
  - a piece's reach (the g7 bishop "길게 열려" with two squares);
  - "c3 supports d5", once more;
  - a reference's position (a knight "not on g1" that is on g1);
  - counts;
  - "a pawn ending" with a knight on the board.
- **The references read a little better:** 19 yes and none rated no.
- **Predictions:** four cards were flagged for predicting a side's plan ("백은 … 균형을 되찾게
  된다"), more than Haiku's two.
- **At nine times the cost, Sonnet buys no accuracy here.** The limit is the inferences the packet
  does not settle, not the model.
- **Haiku 5.5 with guide v5 stays the default.** The owner's game's cards were set back to the
  Haiku ones, which match the server's default model.

## 19. Every position, one or two sentences, the code card's shape (2026-12-07)

The owner (2026-12-07) found the cards too long. They asked for three things:
- the core in one or two sentences;
- the same shape as the move's other cards;
- the cost in time of a card at every move.

**Measured before the change** (Haiku 5.5, a card each):
- reference search 0.2–0.5 s a position;
- filter 1 3–4 s on one engine;
- writing 6–8 s, four requests at a time;
- about $0.0024, mostly the model's reasoning.

**The changes** (the owner took the plan):
- **Selection:** every position §2's rules allow. The 8-ply spacing and the cap of 10 are gone
  (`packet.select_all`).
- **References:**
  - each position takes its 20 nearest games, and `packet.assign` gives them in ply order;
  - a game given to a position is not given again within 8 plies (`RECENT`), so neighbouring
    cards do not cite the same game;
  - filter 1's verdicts are kept by game and ply, as neighbours share games;
  - the game is split between two engines.
- **Writing:**
  - six consecutive positions a request (`BATCH`), so the writer sees its neighbours and does not
    repeat them;
  - eight requests at a time, the model's effort `low`, 8k output tokens a request.
- **Guide v6** (`positional_ko_v6.md`):
  - one or two sentences, about 150 characters and at most 200;
  - the first sentence the position's one core point in strategic terms;
  - the second, only when one fits, a reference's idea with one move it played;
  - what changed since the previous card rather than the same point again;
  - v5's rules on moves, relations, turns and references, kept short.
- **The viewer:**
  - the card in the code card's shape (`code-one`): the head 「국면 해설」 with 「참고 대국」 or
    「포지션」, one line a sentence, then the cited games and the source;
  - the ◇ marks and 「다음 국면 해설 →」 are gone, as nearly every move has a card.

**The owner's game:**

| | v5 (§17) | v6 |
| --- | --- | --- |
| Cards | 9 | 76 |
| Time | 58 s | 129 s (2.5 min for the references alone in a dry run) |
| Requests | 9 | 13 |
| Cost | $0.022 | $0.063 |
| Characters a card | 386–538 | median 103, at most 188 |
| Cards citing a game | 9 | 30 (27 different games among 29 cited) |
| Labels in the text | 0 | 2 |

A game's cards now take about two minutes beside the commentary's six to seven, so they add no
wait. They cost about $0.06 a game, against the commentary's $0.1. The cards were checked in the
browser at ply 14.

v6 has not had a blind review. Its short cards make fewer claims each, but there are eight times
as many.

## 20. v6's blind review and the code reviews (2026-12-07)

The owner (2026-12-07) asked for two checks of §19's merged state: a blind review of the v6 cards
and an independent review of the PX code with UI-8.

### The blind review

- **Cards:** the 92 v6 cards already stored, 76 on the owner's game and 16 on the game of the
  owner's screenshot (`ff9ee1f5…`); 226 sentences. No new writing, so no API cost. v5's four review
  games have no v6 cards, so the comparison with §17 is not on the same games.
- **The tool:** `review.packet` looked for the cards' references again among the 12 nearest games;
  v6 keeps them from 20 (`QUERY_K`). It now searches 20. Its header no longer mentions the best move.
- **Rater:** Codex (gpt-6.2-sol), with the packet of §15 adjusted to v6.

| | v5 (§17, Codex) | v6 |
| --- | --- | --- |
| Sentences | 211 | 226 (92 cards) |
| Wrong sentences in 100 | 8.5 | 15.5 |
| Wrong | 18 | 35 |
| Invented | 0 | 6 |
| References yes / weak / no | 17 / 11 / 1 | 11 / 13 / 12 |
| Cards read as prescriptions | 2 | 6 |

Not passed (§8's marks: at most 10 wrong in 100, half the references yes, no prescription).

**The invented games come from the batches.** Six consecutive positions share one request, and
each position labels its references R1–R5 again. Card 79 on the owner's game cites "Kao–Pacher",
which was ply 76's R5 in the same batch. Others carry a reference's name in Korean transliteration
("고스–과디에로" for Gonzalez Serrato–Anton Guijarro), against the guide.

**The board errors** are of v5's kinds, more often:
- pawns called isolated or passed when they are not;
- a pin's line or a defence wrong;
- a state already past ("before castling" after castling).

The short cards now come at every position, many with little to say.

An engine game ("Spaghet BologNNese_1.1.3 – Starzix 6.1") was among a position's references.

Data: `~/.local/share/calliope/positional/p3e-key.json`, `ratings-v6-codex.json`.

### The code reviews

Codex (gpt-6.2-sol) and Antigravity (gemini-pro-orchestrator-neon) read `git diff 5bdf9ee main`
outside `docs/`; both ran the 28 focused tests (all pass). Codex found no blocker and 12 should-fix
items; Antigravity found three blockers and nine should-fix items. Their findings agree on most points:

| Finding | Codex | Antigravity |
| --- | --- | --- |
| A run whose every batch failed is stored as done with no cards, over earlier cards, and not retried | should-fix | blocker |
| Stopping the server leaves engines and request processes behind; a failed engine start or `quit()` leaks the other | should-fix | blocker |
| The POST accepts any model; no bound on the queue or the cost; a Sonnet commentary run also runs PX on Sonnet; the packet marked for caching though never reused | should-fix | blocker |
| Two concurrent starts queue the same game twice | should-fix | should-fix |
| PX may start before `context.json` is written and write cards on book moves | should-fix | should-fix |
| `Index._search` stops at 12 games, not the caller's `k`, and before the line and own-game filters | should-fix | should-fix |
| The two engines' halves keep separate repeat maps and filter caches | should-fix | should-fix |
| A card with a non-string text or non-list cites aborts the whole run | should-fix | should-fix |
| `relations()`: en passant captures missing; a pinned piece listed as able to capture, its reach overstated | should-fix | should-fix |
| The viewer's polling: duplicate loops, a re-render every 4 s closing open details, one failed poll stops it | should-fix | should-fix |
| The game's own record excluded only by exact (white, black, date) | should-fix | should-fix |
| Players' names, ratings and date sent with every batch, though the guide does not use them | should-fix | should-fix |
| Filter 1 replays the reference without its history (repetition draws missed) | should-fix | — |
| An interrupted index rebuild leaves no index; the identity is counts only | should-fix | — |
| The viewer's sentence split breaks "12. Nf3" and "M. Carlsen" | nit | should-fix |
| UI-8: a move's title keeps 「핵심 장면」 after it stops being one; the start help names the removed panel | nit | nit |

No fixes are made yet; the owner chooses.

## 21. The code reviews' fixes (2026-12-07)

The owner took §20's first proposal: fix the code before the next guide. The fixes, by the
reviews' findings:

**Runs and cost** (`tools/serve/positional.py`, `writer.py`, `web.py`):
- A run whose every request failed is `failed`: nothing is written, the earlier cards stay, and the
  job says why. A run with some failed batches is `partial`: its cards are kept and it is not
  current, so the next start writes the game again. `no_positions` counts as current.
- The cards are written on the server's model only. A POST naming another model is refused (400);
  a game's Sonnet commentary no longer writes its cards on Sonnet (§18). Without cache marks: each
  batch is sent once. At most 150 positions a game (`MAX_POSITIONS`) and 20 games waiting
  (`MAX_QUEUE`).
- Two starts at once queue one run: the check and the queueing under one lock.
- The analysis must match the current engine and build, as for the commentary.
- Stopping the server cancels the run's requests (the client's cancel event) and its reference
  search; the waiting jobs are failed; engines are started one at a time and kept, and each is
  closed even when another fails to close, by the stop if the run lingers.
- The players' names, ratings and the game's date are no longer sent.
- `tools/positional` is part of the code version the launcher compares.

**The references** (`index.py`, `packet.py`, `filters.py`):
- The search widens until the games left after the exclusions and filter 2 reach the caller's `k`
  (20), not until 12 games are read; the lenient stage likewise counts the games left. At one
  distance the higher rated comes first, so filter 2 keeps it whatever `k` is.
- A game whose moves begin with the user's own line, up to the plies a reference shows, is left
  out, whatever its record says.
- One pass in ply order over the whole game: each position's candidates are judged at once over
  the two engines, with one repeat map and one verdict cache (the halves of §19 kept two).
- Filter 1 replays a reference with its game's moves, so the engine sees a repetition; it stops at
  the first blunder.
- The index is built into a separate file and put in place when whole; its identity carries the
  build's time (an index built before has none, and keeps its identity).
- The position's opening names are made from the game when `context.json` is not written yet, so
  no card is written on a book move.

**The packet's relations:**
- an attacker that cannot take is marked: pinned off the line, a king on a defended piece;
- a pawn that can be taken en passant is listed with the pawn that can take it;
- a pinned piece's reach counts only the squares on its pin, marked "(pinned)".

**Answers:** an item whose text is not a string, whose `cites` is not a list or whose `ply` is not a
number is that position's failure, not the run's.

**The viewer:**
- one poll a game for the cards; a failed connection or a server error is read again, later each
  time; the page is drawn again only when the answer changed (open menus stay open);
- 「해설 새로고침」 reads the cards again;
- a card's sentences are not split after a move number ("12."), an initial ("M.") or a move's ! or
  ?; `review.sentences` splits the same way;
- UI-8: a move that stops being a key moment loses the title; the start page no longer names the
  removed panel; a finished run's notice that matters (no plies, the cost limit) stays under the bar.

**Not done:**
- OpenRouter has no output bound for the cards (its client takes none);
- an attacker behind another on the same line (a battery) is not listed;
- cancelling the commentary does not cancel the cards;
- tests of the viewer's polling against a game switch; the polling was checked by reading.

**Measured** on the owner's game, a dry run with the index and two engines, no API: 176 s on an idle machine (under a profiler); main took 4.9 min in a measurement on the same day. Times on this PC vary several-fold with load (two runs of the fixed code took 10–13 min under load). The reference search takes 2.5 s for 76 positions; filter 1 the rest (358 verdicts).

Tests: 43 positional tests pass (15 new), and the server and viewer suites (312 passed, 1 skipped).

## 22. Guide v7: the references' ideas first, the position in broad terms (2026-12-07)

The owner (2026-12-07) asked whether the cards would improve if told to stay vaguer: rather than
claims about the current game, a similar game's idea ("in a similar position of another game, the
idea was …"). §20's errors pointed the same way: 28 of v6's 35 wrong sentences were claims about
the current position, 6 named other positions' games, 1 misdescribed a reference.

**The changes** (branch `agent/px-v7`):
- **Guide v7** (`positional_ko_v7.md`):
  - with a fitting reference, the card's centre is its idea: the game, one move it played and the
    plan in it; the position's character only as much as shows why the idea fits;
  - without one, one sentence on the position's character;
  - square-level facts only as the packet states them: pawn kinds and files from the structure,
    attacks and pins from the relations, castling from the rights and the king's square;
  - players' names in Roman letters as given.
- **Labels per position:** the packet labels a position's references `P76-R1` … (`ref_label`); a
  card keeps only its own position's (`own_cites`), stored as `R1`, so the viewer is unchanged.
- **Engine games:** all the archive's games between engines are TCEC broadcasts (8,331; every game
  with a versioned name is one). The query leaves them out and a new build does not take them
  (`engine_game`). A wider rule (computer, engine, bot, AI) caught human players named Ai and Bot.
- **The review:** a fourth rating, `useful` (yes, some, no); references of older cards found again
  with the old search or, when every search now drops them, by the players' names.

**The review:** v6 and v7 on the same two games, 184 cards mixed blind, one Codex rater
(`p3f-key.json`, `ratings-v6v7-codex.json`). v7 cost $0.071 for the 92 cards.

| Codex, same session | v6 | v7 |
| --- | --- | --- |
| Sentences | 226 | 212 |
| Wrong in 100 | 14.2 | 13.2 |
| Board / invented | 26 / 6 | 26 / 2 |
| Cards citing a game | 30 | 60 |
| References yes / weak / no | 15 / 16 / 5 | 30 / 28 / 2 |
| Cards read as prescriptions | 4 | 1 |
| Useful yes / some / no | 89 / 2 / 1 | 84 / 7 / 1 |

**What changed:**
- **Other positions' games are gone.** v7's two `invented` are moves said to be in a reference
  that are not in its shown plies.
- **The references fit better:** twice as many cited, half rated yes (§8's mark), two rated no.
- **One prescription** against four.

**What did not:**
- **Board errors stayed at 26.** The model still states what the packet does not settle:
  - castling: "not castled yet" for a side that has castled (five cards). The packet gives the
    rights and the king's square, not whether the side castled;
  - material: counts and who is ahead (four cards);
  - a reference's moves told wrongly: a check that was not, a move number, a pawn that did not
    advance (six cards);
  - pawn geometry: what a pawn attacks, whether a pawn is passed.
- **The usefulness rating does not tell the versions apart:** the rater gave `yes` to 173 of 184
  cards.

Not passed: 13.2 wrong in 100 (mark 10), one prescription (mark 0); the references' mark is met.

**Reading.** Vaguer instructions removed the errors that came from the batches and improved the
references, but the model's statements about the position did not become fewer or more careful.
The remaining errors are facts the packet leaves to inference: whether a side castled, the
material balance, the reference's moves in words. They can be given as data.

## 23. Guide v8: the position's facts as a computed summary (2026-12-07)

The owner (2026-12-07), reading §22's cases on their boards, saw that the errors were mostly in
the cards' own reading of the position, less in the cited games. Counted by sentence, v7 erred
about as often in both (12.9 and 13.3 in 100), but its own readings were two and a half times as
many. Several were misreadings of facts already in the packet: the material in points, the
castling rights with the king's square.

**The changes** (branch `agent/px-v8`):
- **A summary** at the head of each position (`packet.summary`), in sentences the writer can repeat:
  - each side's castling, from the game's own moves ("White has castled kingside (9.O-O); its king
    is on g1"), else whether it still can;
  - the material balance in words ("Black is ahead in material by 1 point (28 against 29): White
    has 1 knight more; Black has 4 pawns more");
  - the passed pawns, and which queens remain.
- **A reference's checks** spelled out in its plies (", check", ", checkmate"): v7 read checks into
  quiet moves.
- **Guide v8:** castling, material and passed pawns only as the summary states them; no sweeping
  verdicts on the whole board ("development complete", "about to promote", "the centre is
  locked"); from a reference one move, copied as listed, and nothing about what followed it or
  how often; endings in 「~다」; no words of other languages.

**The review:** v7 and v8 on the same two games, 184 cards mixed blind, one Codex session
(`p3g-key.json`, `ratings-v7v8-codex.json`). v8 cost $0.073. The rater's brief named only the `v7`
folder as off limits; it also said to work from the packet alone.

| Codex, same session | v7 | v8 |
| --- | --- | --- |
| Sentences | 212 | 234 |
| Wrong in 100 | 17.0 | 6.8 |
| Board / invented | 33 / 3 | 15 / 1 |
| Wrong in 100: reference sentences | 29.0 (18 of 62) | 6.8 (4 of 59) |
| Wrong in 100: the card's own reading | 12.0 (18 of 150) | 6.9 (12 of 175) |
| References yes / weak / no | 17 / 37 / 6 | 18 / 29 / 9 |
| Cards read as prescriptions | 5 | 5 |
| Useful yes / some / no | 78 / 14 / 0 | 79 / 12 / 1 |

**The rater varies between sessions:** the same 92 v7 cards had 13.2 wrong in 100 in §22's session
and 17.0 here; their references were rated yes 30 times there and 17 here. Comparisons hold within
a session, not across them.

**What changed:**
- Wrong sentences fell by more than half, below §8's mark of 10 for the first time.
- The references' sentences went from 18 wrong to 4: one move, as written, with checks marked.

**What remains:**
- **Castling, three cards:** "neither king has moved" or "Black's king is still on e8, so both
  sides have yet to place their kings" though the summary says White castled.
- **Material, four cards:** "Black is a pawn up" where the summary says four pawns more; "no
  pieces have been exchanged" just after a rook exchange.
- **Prescriptions, five cards:** "White must decide where the knight goes", "Black's rook has to
  answer the attack", "White has to find balance through activity": the guide's ban on 「~해야」
  is not kept.
- **References:** 18 of 56 rated yes, under §8's half.

Not passed: the references' mark and the prescriptions'. The wrong sentences' mark is met.

## 25. Guide v10: the large view only (2026-12-07)

The owner (2026-12-07), reading v9's cards ("Black's f6 knight attacks White's g4 pawn, which the h3
pawn defends"; "the knight is not defended"): the card is meant for the long-term strategy and the
flow seen in similar games (a knight heading for a wing, a plan not yet possible), and the facts
added since v4 had drawn it into the move commentary's kind of sentence. Their direction: take out
every piece of data and instruction that leads to square-level facts, and write from the position,
the strategy and the long term. Counted by words, the drift was there: cards naming an attack,
defence or pin went 46 (v7), 57 (v8), 67 (v9) of 92; cards naming a plan, structure or wing 34, 45,
25. §24's v9 was not merged; its section is on the branch `agent/px-v9` (commit 6a1b4c5).

**The changes** (branch `agent/px-v10`, from v8):
- **The position, in the large** (`packet.large`, in Korean): the phase; where each king castled,
  and kings on opposite wings; the material and the engine in words; the pawns by wing and the
  majorities; the structure's features by file (isolated, doubled, backward, passed); open and
  half-open files; locked pawns. Not sent any more: the relations (§16), the summary (§23), the
  structure's square lists.
- **The references, as flows** (`packet.reference_large`, `plan_ko`): the differences (for the
  fit), the shown moves as one line, and their flow computed by side: where the moves went by
  wing, each piece's route, the pawn advances and breaks, the captures, checks, castling, and the
  material before and after. Not sent any more: the ply-by-ply detail (§17) and the boards.
- **Guide v10:** the large view and the references' plans, a flow over several moves allowed as
  computed (v8's one-move rule lifted, with the owner's agreement); no square-level attack or
  defence, no next-move talk, no prescriptions.
- **The review** rates each card's level: strategic, mixed or tactical; "useful" means a plan or
  the position's character.
- §24's bug (the per-side counts shadowed since v8) is fixed here too.

**The review:** v8 and v10 on the same two games, 183 cards mixed blind, one Codex session, with the
new rubric (`p3i-key.json`, `ratings-v8v10-codex.json`). v10 cost $0.050 (v8 $0.073).

| Codex, same session | v8 | v10 |
| --- | --- | --- |
| Sentences | 234 | 211 |
| Wrong in 100 | 7.3 | 13.7 |
| Board / invented | 16 / 1 | 24 / 5 |
| Level strategic / mixed / tactical | 32 / 27 / 33 | 79 / 11 / 1 |
| Useful yes / some / no | 41 / 20 / 31 | 74 / 16 / 1 |
| References yes / weak / no | 31 / 22 / 3 | 38 / 40 / 6 |
| Cards read as prescriptions | 3 | 2 |

**What changed:** the kind of card, as the owner asked: tactical cards from 33 to 1, strategic
from 32 to 79, useful by the new measure from 41 to 74.

**What got worse:** wrong sentences nearly doubled.
- **The references' flows retold out of order, 9:** "after castling, the queen went to e2" where
  Qe2 came first. The flow gives each piece's route but not when, so the writer invents the order
  between pieces.
- **Games from another position, 4 invented:** names from a neighbouring position's references in
  the batch, as before §22's labels; and one card with moves not in its excerpt.
- **The guide's placeholder copied:** two cards wrote 「○○–○○ 대국」 for the players' names.
- **Board, 10:** castling once ("both kings still in the centre"), counts three times (passed
  pawns, pawns more), and four square-level sentences the guide forbids ("the knight on b4 eyes
  the c-pawn").

The marks: wrong sentences under 10 (not met); references half yes (38 of 84, not met); no
prescriptions (not met, 2).

## 27. Guide v12: the balance in words, the references' plans without moves (2026-12-07)

The owner (2026-12-07): from v10, keep away from direct moves and evaluate the position and its
balance; the cards' length unchanged. §26's v11 is on its branch, not merged.

**The changes** (branch `agent/px-v12`, from v10):
- **Guide v12:**
  - the balance in the engine's direction, its reasons from the computed features (wings, passed
    and isolated pawns, files, kings, material, phase), not from reading what each piece aims at
    (v11's errors);
  - a reference's plan in words (which piece went to which wing, which pawns advanced, what
    changed), without moves, move numbers, order or counts (v10's retellings out of order);
  - the players' names shown by a plain example. A first run with a bracketed placeholder
    「(백 선수 성)–(흑 선수 성)」 had 57 cards copying the brackets; it was rewritten before the
    review.
- **Three positions a request** instead of six.

**The review:** v10 and v12 on the same two games, 183 cards mixed blind, one Codex session
(`p3k-key.json`, `ratings-v10v12-codex.json`). v12 cost $0.058; its cards average 145 characters
(v10 124), three sentences.

| Codex, same session | v10 | v12 |
| --- | --- | --- |
| Sentences | 211 | 265 |
| Wrong in 100 | 18.0 | 15.8 |
| Board / invented | 33 / 5 | 40 / 2 |
| Level strategic / mixed / tactical | 70 / 18 / 3 | 78 / 14 / 0 |
| Useful yes / some / no | 72 / 18 / 1 | 86 / 6 / 0 |
| References yes / weak / no | 49 / 31 / 4 | 51 / 35 / 3 |
| Cards read as prescriptions | 2 | 2 |

The rater was stricter in this session: the same v10 cards had 13.7 (§25) and 11.8 (§26).

**What changed:** fewer wrong sentences in the same session, more useful and strategic cards,
games from another position 5 → 2; move notation in cards 19 → 3.

**What remains:**
- **"The pawns are symmetric", 16 sentences:** from the packet's line 「어느 날개에서도 폰 수가
  같다」 (equal counts by wing), read as a symmetric structure where the files differ (d4 against
  c6 and e7). The largest single cause, and the packet's.
- **References retold, about 12:** an order implied ("castled, then the rook went to d8"), a
  capture named wrongly, a result claimed beyond the shown moves; one with the colours reversed.
- **Material and castling, 4:** "ahead in pieces" for one pawn, "still to castle" after castling.

The marks: none met (wrong 15.8 in this session; references 51 of 89 yes; prescriptions 2).

## 28. Guide v13: the pawns' symmetry computed (2026-12-07)

§27's largest cause was the packet's own line 「어느 날개에서도 폰 수가 같다」 (equal pawns by
wing), read as a symmetric structure. The owner (2026-12-07) merged v12 and asked to go on.

**The change** (branch `agent/px-v13`, from main after v12): the packet says whether the pawns stand
on the same files in the same numbers 「양쪽 폰이 같은 파일에 같은 수로 있다(대칭 구조)」, and if not,
which files only one side has 「양쪽 폰의 파일 배치가 달라 대칭 구조가 아니다 (백에만 폰이 있는 파일: d;
흑에만 폰이 있는 파일: e)」. The equal-counts line is gone. Guide v13 names the symmetry among the
computed facts; nothing else changes.

**The review:** v12 and v13 on the same two games, 184 cards mixed blind, one Codex session
(`p3l-key.json`, `ratings-v12v13-codex.json`). v13 cost $0.064.

| Codex, same session | v12 | v13 |
| --- | --- | --- |
| Sentences | 265 | 258 |
| Wrong in 100 | 15.8 | 15.1 |
| Board / invented | 40 / 2 | 39 / 0 |
| Level strategic / mixed / tactical | 89 / 3 / 0 | 86 / 6 / 0 |
| Useful yes / some / no | 83 / 9 / 0 | 87 / 5 / 0 |
| References yes / weak / no | 44 / 42 / 3 | 45 / 37 / 1 |
| Cards read as prescriptions | 3 | 3 |

The same v12 cards had 15.8 in §27's session too.

**What changed:** the symmetry errors went from 14 to none, and no game was invented.

**What remains** (v13's 39):
- **The references retold, about 22:** an order implied between moves ("castled, then the knight
  went back"), a route's start read as a move ("the rook went to the d-file" for a rook already on
  d8), an advance called a pawn break, "the second file" for the second rank, a result beyond the
  shown moves. Without moves the writer still paraphrases the routes, and the paraphrase errs.
- **Material, 4:** "ahead in pieces and pawns" where only the pawns differ: the packet's
  「기물은 흑이 2점 앞선다」 uses 기물 for the material with pawns, read as the pieces.
- **The board, about 10:** where a side's pawns are ("Black's pawns are on the kingside" with a
  queenside passer), a blocked pawn's blocker, a file called open.

The marks: none met (wrong 15.1; references 45 of 83 yes; prescriptions 3).

## 29. The packet reworded: material and the references' flows (2026-12-08)

§28's remaining errors were mostly the references retold (about 22) and material read as pieces
(4). The owner (2026-12-08) merged v13 and chose to change the packet's wording only, not the guide.

**The changes** (branch `agent/px-v14`, from main after v13):
- **Material:** the points with the pawns, the pieces without them and the pawns, each said apart
  「기물 점수(폰 포함)는 흑이 2점 앞선다. 폰을 뺀 기물 점수는 같다(백은 나이트 1개, 흑은 비숍 1개가
  더 많다). 폰은 흑이 2개 더 많다.」 (v13: 「기물은 흑이 2점 앞선다」, read as the pieces).
- **A reference's flow:**
  - castling among a side's routes, in the order each piece first moved (v13 listed it last, and the
    writer told it as the last thing done);
  - a rook's or queen's straight step named by its file or rank 「퀸 a2→e2(2랭크 안에서)」 (v13: 「2파일」
    for a2→e2, 「d파일로 돌렸다」 for d8→d5);
  - the advances that are not breaks said to be none 「모두 상대 폰과 닿지 않은 전진이다(폰 브레이크가
    아니다)」 (v13 called plain advances breaks);
  - each capture with its square and its captor 「g5의 나이트(폰으로)」 (v13's bare list was retold
    with the wrong captor).
- **Guide v14:** v13's text under a new name, so the server writes the cards again.

**The review:** v13 and v14 on the same two games, 184 cards mixed blind, one Codex session
(`p3m-key.json`, `ratings-v13v14-codex.json`). v14 cost $0.068; its cards average 157 characters
(v13 149); the packet is about 8% longer.

| Codex, same session | v13 | v14 |
| --- | --- | --- |
| Sentences | 258 | 285 |
| Wrong in 100 | 20.5 | 14.0 |
| Board / invented | 53 / 0 | 39 / 1 |
| Level strategic / mixed / tactical | 80 / 12 / 0 | 77 / 14 / 1 |
| Useful yes / some / no | 80 / 12 / 0 | 76 / 15 / 1 |
| References yes / weak / no | 40 / 40 / 3 | 39 / 44 / 4 |
| Cards read as prescriptions | 3 | 2 |

The rater was stricter in this session: the same v13 cards had 15.1 in §28's. It also miscounted
some material itself (ply 38: "the bishops and the extra knights offset each other", where White's
two knights against Black's bishop are three points).

**What changed** (the raters' reasons split roughly by keyword): wrong captures 14 → 6, plain
advances called breaks 4 → 1, a rank called a file 3 → 0.

**What remains** (v14's 40):
- **Order implied, about 11:** 「나이트를 d5로 보낸 뒤 킹사이드 캐슬링」 where castling came first. The
  flow lists castling first; the writer still tells an order and gets it wrong. The guide already
  says not to tell the order.
- **Material and pawn counts, about 9**, a few of them the rater's own miscounts: "one pawn more"
  where Black has four.
- **A route's start, about 5:** "the rook went to the g-file" for a rook already on g1.

The marks: none met (wrong 14.0; references 39 of 87 yes; prescriptions 2).

## 30. Guide v15: the references' changes told together, twelve frames after the opening (2026-12-08)

§29's largest cause was an order implied between a reference's moves (about 11); the cards right
after the opening read alike ("the kings are still in the centre", "White's d-pawn against Black's
e-pawn"). The owner (2026-12-08): do not tell the writer not to say the order; tell it to describe the
changes together, with examples; and give ten or more frames for the positions after the opening.

**The changes** (branch `agent/px-v15`, from main after v14):
- **Guide v15:**
  - a reference's changes told as one scene, joined by 「~하면서」, 「~와 함께」, 「~하는 사이」,
    「~하는 동안」, with five examples, in place of the rule against telling the order;
  - for the phase 「오프닝에서 미들게임으로 넘어가는 단계」, twelve frames with an example each,
    eight for the position (the centre's shape, the kings, opposite castling, a wing's pawns, an open
    file, the balance and its reason, this move's change, a lasting weakness) and four for a reference
    (forces gathered on a wing, the two sides on different wings, development completed, the structure
    changed), a different one from the card before.

**The review:** v14 and v15 on the same two games, 184 cards mixed blind, one Codex session
(`p3n-key.json`, `ratings-v14v15-codex.json`). v15 cost $0.075; its cards average 165 characters
(v14 157).

| Codex, same session | v14 | v15 |
| --- | --- | --- |
| Sentences | 285 | 281 |
| Wrong in 100 | 10.2 | 12.1 |
| Board / invented | 28 / 1 | 33 / 1 |
| Level strategic / mixed / tactical | 77 / 15 / 0 | 74 / 18 / 0 |
| Useful yes / some / no | 83 / 9 / 0 | 84 / 7 / 1 |
| References yes / weak / no | 37 / 46 / 4 | 39 / 39 / 3 |
| Cards read as prescriptions | 2 | 1 |

The same v14 cards had 14.0 in §29's session.

**What happened:**
- **The order errors stayed (about 8 → 11).** Joined by 「~하면서」, the moves still came with a
  relation the shown moves do not have ("the king came in, and with it the pawns advanced", where the
  pawns went first).
- **The opening cards still read alike.** Of the owner game's 18 cards up to ply 24, most still open
  with the kings in the centre and the d- and e-pawns; the writer mixed several frames into a card
  instead of choosing one. Frame 1's example (White's e-file and Black's d-file half-open) is the
  owner game's own structure; three cards told it reversed.
- **Player names halved:** cards naming one player only ("Krallis 대국") 10 → 32.
- **Castling rights, 2:** the packet's 「캐슬링할 수 있다」 does not say which side; White had lost
  the queenside.

**Reading:** the guide's frames did not make the cards differ; the positions after the opening
differ little in the packet either, and the writer follows the packet. Not to be merged.

The marks: none met (wrong 12.1; references 39 of 81 yes; prescriptions 1).

## 31. Guide v16: a reference in one sentence, its largest movement (2026-12-08)

The owner (2026-12-08): drop §30's v15 and finish quickly; stop once the wrong sentences are low.
Half of v14's errors came from retelling several moves of a reference (the order, the captures, a
route's start); v8's "one move" rule had cut the references' errors from 18 to 4.

**The changes** (branch `agent/px-v16`, from main after v14):
- **Guide v16:** a reference told in one sentence, its largest movement only (the wing the play went
  to, or what changed: a passed pawn made, the queens exchanged, the king come out, the centre
  opened), not several pieces' routes; the rule against telling the order removed with it.
- **Packet:** castling rights by side 「킹사이드로만 캐슬링할 수 있다」 (§30's two errors).

**The review:** v14 and v16 on the same two games, 184 cards mixed blind, one Codex session
(`p3o-key.json`, `ratings-v14v16-codex.json`). v16 cost $0.066; its cards average 160 characters.

| Codex, same session | v14 | v16 |
| --- | --- | --- |
| Sentences | 285 | 278 |
| Wrong in 100 | 10.9 | 12.6 |
| Board / invented | 30 / 1 | 34 / 1 |
| Level strategic / mixed / tactical | 72 / 20 / 0 | 67 / 23 / 2 |
| Useful yes / some / no | 85 / 7 / 0 | 81 / 11 / 0 |
| References yes / weak / no | 50 / 35 / 2 | 50 / 36 / 2 |
| Cards read as prescriptions | 2 | 3 |

**What happened:** the writer still retold several moves of a reference (the order errors stayed at
about 8, wrong captures 4 → 7), and copied the example's players into one card. The same v14 cards had
14.0, 10.2 and 10.9 in three sessions; v15 and v16 each came out about two points above v14 in theirs.

**Reading:** after v14, the guide's changes move the rate within the raters' spread, and the
references' retellings do not yield to the guide. Not to be merged.

The marks: none met (wrong 12.6; references 50 of 88 yes; prescriptions 3).

## 32. Closed at guide v14 (2026-12-08)

The owner (2026-12-08): end here, with v14's present result as the last record. Main keeps guide
v14 and §29's packet; Haiku 5.5 writes the cards. §30's v15 and §31's v16 stay on their branches.

**v14's result**, the same 92 cards (285 sentences) rated in three Codex sessions:

| Codex session | §29 | §30 | §31 |
| --- | --- | --- | --- |
| Wrong in 100 | 14.0 | 10.2 | 10.9 |
| Useful yes / some / no | 76 / 15 / 1 | 83 / 9 / 0 | 85 / 7 / 0 |
| References yes / weak / no | 39 / 44 / 4 | 37 / 46 / 4 | 50 / 35 / 2 |
| Cards read as prescriptions | 2 | 2 | 2 |

The rate is 10 to 14 wrong in 100, at or above §15's mark of 10; the references and the
prescriptions did not meet theirs. The raters' spread on the same cards (about four points) is as
large as the last guides' effects: v15 and v16 each came out about two points above v14 in their own
sessions.

**What remains:** about half the wrong sentences retell a reference over several moves (an order
implied, a wrong captor, a route's start); then material and pawn counts, a few of them the raters'
own miscounts.

**Not taken up**, should the work resume:
- the reference's sentence written by the code from the computed flow, the writer telling the
  position only (the retellings gone; the sentence fixed in shape);
- §31's castling rights by side 「킹사이드로만 캐슬링할 수 있다」, a packet change that stands alone
  (commit 6e63223 on `agent/px-v16`);
- a check after the answer, which the owner did not want in the first draft.
