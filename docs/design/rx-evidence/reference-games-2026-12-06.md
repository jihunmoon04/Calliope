# Reference games for positional commentary: the RG-0 experiment (2026-12-06)

**Question.** The owner (2026-12-06) asked whether a similar position in real games could show a
club player a playable plan, with the cited game itself as the evidence. If so, a separate harness
would comment the user's positions freely from openings, reference games and endgame data. This
is step 2 of the plan Codex (GPT-6.2-Astra) and Antigravity (Gemini 4 Hydrogen) proposed. Step 1
is the opening names and tablebase verdicts (CX-1).

**Answer.** Not yet, for the games the app sees. The nearest reference games do carry a signal:
their moves, played in the user's position, are far better than those of random games with the same
material. But after the opening phase of a 750-rated game, no close reference exists. The material
is soon unbalanced (a piece up or down) in a way tournament games rarely reach. Low-rated online
games reach such positions, but their moves are poor. Three of the ten positions had a usable
reference, against the seven the pass mark asked for.

## Setup

- **Queries.** Ten quiet middlegame decision positions of the owner's latest game (Labadi5 733 –
  moorumuru 754, 175 plies): the positions before plies 18, 21, 25, 28, 31, 41, 55, 59, 67 and 77.
  Each is a move the code commented with an evaluation only (KO-2's quiet moves). From ply 25 on,
  White is three to six pawns' worth down.
- **References.**
  1. Lichess broadcast games of September to November 2026 (CC BY-SA 4.0): 93,903 finished
     standard games from tournaments of every level, mostly 1600–2700.
  2. A control on amateurs: 98,984 rated rapid and blitz games with both players at 600–1200, from
     the first 300 MB of the Lichess November 2026 dump (CC0).
- **Matching** (`tools/refgames/experiment.py`).
  - Candidates: every position at plies 12–140 with the same side to move and the same count of
    each piece type per colour.
  - Distance: 2 × the differing pawn squares (a central file counts 1.5), plus the kings'
    Chebyshev distances (+3 for a king on the other wing), plus 0.5 × the other pieces' differing
    squares.
  - Kept: the three nearest, chosen before their outcome is read, and three random candidates as a
    control.
- **Transfer** (Stockfish 19, depth 14).
  - Each reference's next move by the side to move, and its own moves over the next eight plies
    (plan moves), are played in the query position when they are legal there.
  - Each is scored by its loss against the engine's best (centipawns, capped at 500).
  - A good move loses at most 30.

## Results

| | Broadcast, nearest | Broadcast, random | Amateur, nearest | Amateur, random |
|---|---|---|---|---|
| References (of 30) | 29 | 29 | 30 | 30 |
| Next move legal in the query | 8 | 4 | 8 | 1 |
| Its mean loss (cp) | 21 | 233 | 190 | 500 |
| Next move good | 6 | 1 | 2 | 0 |
| A plan move legal | 12 | 11 | 17 | 6 |
| A plan move good | 6 | 1 | 6 | 0 |
| Mean distance | 24.9 | 41.2 | 25.0 | 45.2 |

The player's own moves at these ten positions lost 53 cp on average, and 4 were good.

**By position** (broadcast games):

| Query | Candidates | Nearest distance | Note |
|---|---|---|---|
| ply 18, 9...Nbd7 | 206,422 | 6.0 | Both nearest games (1794–1650, 1963–1650) played ...Bd6, a good move here (loss 8–9) |
| ply 21, 11.g4 | 218,175 | 8.0 | a4 (Mani 2311 – Kreken 2347) loses 20; the plan moves Qe2 and Bb3 lose 22 and 45 |
| ply 25, 13.d5 | 18,887 | 18.0 | One reference's Qe2 loses 22 |
| ply 28, 31 | 461, 517 | 22–25 | No reference move is legal in the query |
| ply 41 | 2 | 40.0 | Material all but unique |
| ply 55, 59, 67, 77 | 30–43 | 22–37 | No reference move is legal in the query |

## Reading

- **Similarity works where there is something similar.** In the opening phase, the near-identical
  tournament positions gave moves the engine rates as good, and they are citable: players,
  ratings, event, year, the moves that followed, the result.
- **Amateur middlegames have no master counterpart.** Exact material matching finds tens of
  candidates or fewer, at distances where no move transfers. Low-rated games cover the unbalanced
  material but teach the wrong moves: their nearest references lost 190 cp a move. They can count
  results, but they cannot model a plan.
- **Next steps if the idea is kept:**
  - Relax the match: material by class (a piece up or down, not which piece), the pawn structure
    alone for structural plans.
  - Use the whole broadcast archive (1.34M games) or Lichess's 2300+ games for depth.
  - Judge plans by idea, a pawn break or a piece route, rather than by an identical move.
  - Each is a new experiment. On this evidence the reference games would cover the opening phase,
    where step 1's opening names already reach, more than the middlegame that needs them.

## Not done

The blind qualitative review of the references was not run. Seven of the ten positions had no
reference whose move could be played in the query, so the pass mark (seven of ten illuminating a
playable idea) could not be met. The packet (`tools/refgames/report.py --packet`) is ready if the
owner wants the opening-phase references read.

Data and outputs stay outside the repository, under `~/.local/share/calliope/refgames/`
(`queries.json`, `found.json`, `found-amateur.json`, `packet.md`, `key.json`). No API cost.

## Addendum: club-level positions (same day)

The owner asked whether stronger players' games would find references more easily. Ten held-out
positions (plies 30 and 50, no check, no capture) were taken from August 2026 broadcast games with
both players rated 1800–2200, which the index (September to November) does not hold. They were
run the same way against the broadcast games.

| | Nearest | Random |
|---|---|---|
| Next move legal in the query (of 30) | 15 | 2 |
| Next move good | 6 | 0 |
| A plan move good | 11 | 1 |
| Mean distance | 13.6 | 51.8 |

- **Coverage is much better.** Every position had candidates (116 to 77,047), and 7 of 10 had a
  nearest reference at distance 17 or less. In the owner's game it was 3 of 10.
- **Two cautions:**
  - A transferred move can still be refuted by a tactical difference the distance does not see:
    nearest references' next moves lost 478, 377, 648 and 1,180 cp in four cases. A reference
    should be cited only when the engine accepts its move or plan in the user's position.
  - The nearest three were often three plies of one game (Krause–Morschel three times): keep one
    position a game.
- Two queries matched other games exactly at both ply 30 and ply 50 (a shared long line). That
  suggests a theory or repetition line worth checking before citing.

## RG-1: the whole archive, one position a game, the engine's check, a blind review

The owner asked for the strengthened run without limiting it to open games (2026-12-06).

**Changes** (`tools/refgames/experiment.py`):
- One position a game: the game's nearest position to each query. The eight nearest games are
  kept.
- A reference stands when one of its side's next four moves is legal in the query and loses at
  most 50 cp there (Stockfish 19, depth 14). The three nearest that stand are kept.
- The index is the whole Lichess broadcast archive: 82 months from 2020-01 to 2026-11, about 1.34M
  games, comments stripped (`fetch.py`). The query games' own records are left out.

**Queries.**
- 21 positions of the owner's game: every eighth ply from 10 to 170, open or not.
- 20 positions from ten held-out August 2026 games with both players rated 1800–2200 (plies 30 and
  50, no check, no capture).
- A position is open when the engine's evaluation is within 2.00 and the material within a pawn.

| Set | Positions | With a reference that stands | Random references that would pass |
|---|---|---|---|
| Club, open | 16 | 14 | 7 of 48 |
| Club, decided | 4 | 3 | 0 of 12 |
| Owner, open | 5 | 3 | 3 of 15 |
| Owner, decided | 16 | 10 (mostly queen against bare king) | 5 of 48 |

**Blind review.**
- The packet (`report.py --min-pieces 8`) holds the 21 positions of eight or more pieces with a
  standing reference: 17 club, 4 owner.
- Each position shows its standing references and three random ones, shuffled: 108 references.
- Codex (GPT-6.2-Sol) and Antigravity rated each one: does it show a plan a club player could use
  in the query position?
- Scored by `score_blind.py`:

| | Codex: stood | Codex: random | Antigravity: stood | Antigravity: random |
|---|---|---|---|---|
| Club, yes / weak / no | 20 / 10 / 5 | 6 / 11 / 34 | 12 / 9 / 14 | 0 / 1 / 50 |
| Owner, yes / weak / no | 7 / 3 / 0 | 1 / 3 / 8 | 5 / 3 / 2 | 0 / 0 / 12 |
| Positions with a standing reference rated yes | 16 of 21 | | 10 of 21 | |

The two raters agreed on 64 of 108. 16 of 21 positions had a standing reference that at least one
rater called usable, and 10 of 21 had one that both did.

**Reading.**
- **The signal is real.** Both raters found standing references usable far more often than random
  ones of the same material: 34–57% against 0–12%.
- **Not reliable enough to cite unread.** By the pass mark (seven of ten positions), Codex passes
  (club 13 of 17) and Antigravity does not (club 7 of 17).
- **Antigravity's "no" for standing references names two failures:**
  - The reference's plan rests on piece placements the query lacks (a pinned rook, a queen on
    another square, castling rights already lost). A single legal, sound move passes the engine's
    check without the plan transferring.
  - The reference side blundered within the moves shown, so the game is a poor example.
- **Next filters** (all free):
  - require more of the reference's plan to transfer (two or more of its side's next moves);
  - check the reference's own continuation with the engine and drop games that blunder in it;
  - weigh piece placement more.
- A writer model reading the references, with the engine at hand, can make the raters' judgement
  itself. That suggests the new harness should receive references as candidates and cite one only
  when it applies, rather than cite whatever the retrieval returns.
