# Lines in the misses and in human notes (2026-12-02)

**Question.** Should Calliope supply lines to the facts stage before the agent asks for them? For
example: the game's own continuation, a longer best line, or the line that refutes a tempting
alternative.

**Answer: not on this evidence.** The two moments that miss their decisive cause in every
judging already had those lines in hand. Human annotators mostly add lines the analysis already
holds. The one kind they add that the analysis does not hold is the refuted tempting
alternative, and it is a master's habit that the key causes do not test.

## 1. Where the decisive causes are missed

Five judge v2 judgings of the same eight games (train and validation, three tier-2 moments a
game) were tallied by the reference's route for each key cause:

| Judging | Revision |
| --- | --- |
| `bfdeec9a` | 18a |
| `ab949ae3` | 18b |
| `b9505a57` | 19a |
| `54fa1a41` | 19b |
| `97ef7175` | 20 |

`in_digest` means the cause is in the ply digest. `on_request` means the reference needed a
requested line to state it.

| Decisive causes | Explained | Partly | Not |
| --- | ---: | ---: | ---: |
| `in_digest` (100) | 92 | 8 | 0 |
| `on_request` (14) | 3 | 9 | 2 |

Two moments miss in all five judgings, and both are `on_request`:

- **`185264271324-45` (23.Rxe5), partly ×5.** The reference compares two lines:
  - 23.dxe5 … to +6.75;
  - 23.Rxe5 Rxe5 24.dxe5 Qxe5 25.Nxc4 Qxc3, where the queen hits a1 and c1.
- **`185371835722-30` (15...Nxf2), not ×2, partly ×3.** The reference rests the move's grade on
  the game: 16.Rxf2 Bxe3 … 19...Qxa1+, which wins both rooks.

In rev. 20's runs (`01M8E34TD8F3CMSHHZG7YHBAJW`, `01M8E36240NAXHDYQGPNFM6V40`), the agent called
`compare_lines` at both moments. Each answer held the played, best and game lines, 10 to 16 plies
with material per ply:

| Moment | Line in the `compare_lines` answer | Material |
| --- | --- | --- |
| `185264271324-45` | best: 23.dxe5 … | end +2.88 |
| `185264271324-45` | played: 23.Rxe5 … 25.Nxc4 Qxc3 | |
| `185264271324-45` | game: … 27...Qxa1 | |
| `185371835722-30` | game: 16.Rxf2 Bxe3 17.Qf1 Bxf2+ 18.Qxf2 Qxb2 19.Nd2 Qxa1+ | −7 at Qxa1+ |

At ply 30 the agent also explored the game line to 18...Qxb2. Its commentary then took the
engine's reply 16.Kxf2 as the decisive cause, where the reference takes the game's 16.Rxf2.

So the lines were there. The misses are a choice of which line is the cause, and that choice is
in part the reference's own reading. Supplying the same lines again would not change it.
Fitting the harness to these two Validation moments would fit Validation.

## 2. What lines human annotators add

`python -m tools.rx.corpus lines` (depth 12, the digest's) classed every variation the corpus's
studies attach to a game move: 824 variations on 655 moves. The King's Gambit course
(`xgQMhF6P`, 203 variations) is an opening study, not game commentary, and is left out below.
That leaves 620 alternatives to a game move. Of all 824 variations, only 3 repeat the game's
move and then leave the game.

| Annotators | Alternatives | Better for the mover | Worse | Similar |
| --- | ---: | ---: | ---: | ---: |
| Masters (`en_master_annotated`) | 325 | 73 | 77 (24%) | 175 |
| Players on their own games (`en_player_annotated`) | 256 | 163 | 26 (10%) | 67 |
| Korean game analyses (`ko_game_analysis`) | 39 | 30 | 1 | 8 |
| **All** | **620** | **266 (43%)** | **104 (17%)** | **250 (40%)** |

"Better" and "worse" mean at least 50 cp apart from the game's move, by the engine at depth 12.

The engine's first five moves at the move's position (the digest's best and other lines) hold:

- **better** alternatives: 263 of 266 (207 as its first move);
- **similar** alternatives: 218 of 250;
- **worse** alternatives: 56 of 104. The other 48 are outside the first five.

What the lines look like:

- **Length:** a median of 5 plies for better alternatives, 4 for worse and 6 for similar; 198 of
  620 (32%) run past 8 plies.
- **Worse alternatives** are the "why not the tempting move" lines: a median of −218 cp against
  the game's move. 77 of 104 hold a capture, and 14 end in mate.

## 3. What follows

- **The lines a key cause needs are already served.** `compare_lines` gives the played, best and
  game lines with material. The digest gives the best and the other first-five lines.
  Measured misses come from which line is taken as the cause, not from a missing line.
- **The one gap human notes show is the refuted tempting move.** About a quarter of a master's
  lines refute a natural alternative that the engine would not rank. Players on their own games
  rarely write one. The references' key causes come from the analysis, so M2b cannot see this gap.
  Adding such lines would change what the commentary covers. It would not fix a measured
  failure, so it would be a new direction in its own right.
- **The eight games have been measured through twenty revisions.** A score on new games is the
  check the current numbers lack. The corpus set (`manifest.CORPUS`, eight amateur games,
  `tools/rx/corpus.py`) holds them. It needs references with reviewed key causes before it can be
  judged. `python -m tools.rx.corpus hints` gives the reviewer the human comments beside each
  moment, as leads.

The per-variation rows (no comment text) are in `RX_DATA/corpus/lines.jsonl`, outside the
repository.
