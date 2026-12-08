# Agent change log

One entry a change (TB-D §2 P1). Each entry gives the date, what changed, why, the commit and the score
row it produced (`docs/design/rx-evidence/scorecard.jsonl`, by its `name`). A change between milestones
needs an entry here, its tests and a score row. A design document is written only for a new direction,
and an independent review happens at milestones (CLAUDE.md).

## 2026-11-10 — TB: the Claude API, the score command, harness rev. 9 (branch `agent/tb`)

**Commit:** d891913, 94e5596 (the change; its score row follows it).

Design: `agent-tb-design.md` rev. 4 (re-review READY_WITH_CORRECTIONS, applied).

- **C, the Claude API.** A model named `claude-…` goes to Anthropic's Messages API through the official
  SDK (`anthropic==2.7.0`, in the `agent` extra), in the request child (`tools/rx/claude.py`,
  `tools/rx/request.py`).
  - The answer is normalized for the loop (`content`, `tool_calls`), with its original blocks kept in
    `blocks` and sent back unchanged.
  - Tool answers become `tool_result` blocks first in one user turn; `[tool error]` becomes
    `is_error`.
  - Request settings: `max_tokens` 16,000 (the judge's 4,000), effort `medium` unless named.
  - A cut answer is logged only, never kept or run; two cuts in a row are `moment_cut`. A refusal is
    `moment_refused`.
  - `usage.input_tokens` is the total input (uncached, cache read and cache write); the parts are
    kept beside it.
  - Cost comes from a price table with Haiku 5.5's 100k step.
  - The default model stays `anthropic/claude-haiku-5.5` on OpenRouter: the owner uses OpenRouter's
    credit first (on 2026-11-10, $6.73 left of the key's $50 limit), then the Claude API (about $20 a
    month). An OpenRouter Anthropic model's requests are counted by the Claude API's free
    `count_tokens` when its key is set.
- **P2, the score command** (TB-D rev. 5).
  - `python -m tools.rx score run` runs H on 184800218248 and 185264271324, one run each, and makes
    judge v2's bundle.
  - A Claude Code session judges it with judge v2, and its transcript is audited.
  - `score finish` writes the scorecard row from the audited judgings. A moment without commentary is
    a failure in the rates.
  - `judge_v2r`, an API judge from rev. 4, was removed before any use (the owner: judging runs in
    Claude Code sessions).
- **B, harness rev. 9 (tools v10).**
  - **Tools v10:** answers and descriptions point to `detail(ref)`, never to the full view
    (`agent_tools_v10`, `agent_guidance_v15`).
  - **The rev. 9 harness:**
    - serves 10 tools without `view`; the gate drops a `view` that is still sent;
    - refuses a tool answer above 24,576 bytes, with a message by tool;
    - uses `harness_guide_v1` as its system message;
    - starts each moment in a conversation of its own with the story so far (`harness_v5`).
  - **The guard** (`tools/rx/guard.py`) counts every request before it is sent:
    - over 80k it compacts: notes, `tool_choice` none, at most 2k tokens, one restart a moment;
    - over 95k after the restart, `moment_budget`;
    - on OpenRouter it estimates against 85k.
  - **Ends:** moment ends (`moment_budget`, `moment_cut`, `moment_refused`) go on to the next moment;
    the run's bounds end the run. A run may have a cost bound (`--cost`).
  - **Versions:** tag `agent-tools-v9` (main 5c8a779) and its server worktree, so rev. 8 still runs on
    v9 (`--tools v9`). `server-worktree` now reads the checkout's line endings from its files, since
    WSL's git does not see the Windows checkout's `core.autocrlf`.
- **Smoke run** (not a score row: no judging), rev. 9 on OpenRouter (`anthropic/claude-haiku-5.5`),
  185264271324, run `01M71XY3E06MQBHDVTCJ1SQEX5`. Against the same game in `af-pilot-2` (rev. 8, run
  `01M7040XE87FH2931G9X9HCSJA`):

  | | rev. 8 (af-pilot-2) | rev. 9 (smoke) |
  | --- | --- | --- |
  | End, moments submitted | done, 3 of 3 | done, 3 of 3 |
  | Requests | 38 | 29 |
  | Largest request (input) | 146,721 | 66,952 |
  | First request (fixed prefix + task) | 18,813 | 15,385 |
  | Input tokens | 2.89M | 1.16M |
  | Cost | $0.231 | $0.062 |

  - The guard's estimate (OpenRouter) was 66,502 against 66,952 used.
  - No compaction, refusal or cut happened.
- **Score rows** (`scorecard.jsonl`, both on OpenRouter, judged by judge v2 in Claude Code sessions on
  `claude-opus-5-5`, audits passed):

  | | `tb-rev8-openrouter` (rev. 8, tools v9) | `tb-rev9-openrouter` (rev. 9, tools v10) |
  | --- | --- | --- |
  | Completion | 6 of 6 | 6 of 6 |
  | Largest request (input used) | 148,262 / 130,205 | 75,957 / 76,659 |
  | Cost of the two runs | $0.382 | $0.167 |
  | M1b (wrong per 100 sentences) | 4.55 (2 of 44) | 6.12 (3 of 49) |
  | M1s | 0 | 0 |
  | M2b (decisive causes explained) | 0.667 (4 of 6) | 0.833 (5 of 6) |
  | Score | 4.17 | 4.33 |

  - Every wrong sentence in both rows is the same kind: a side misread (`piece_or_side`), or a
    material change read the wrong way. Rev. 8 had two; rev. 9 had three, plus one `doubtful` (a
    garbled sentence).
  - One run a game and six moments are too few to tell the two revisions' quality apart. A
    difference of one sentence or one cause is inside the noise.
  - What the rows do show: rev. 9 holds every request under 100k and costs 44% of rev. 8, with no
    loss of completion.

## 2026-11-10 — rev. 9's guide condensed (`harness_guide_v2`, TB-D B2)

**Commit:** 1a8dc6b, cef18c3 (the change; its score row follows it).

- **What changed.** The system message of rev. 9 is `harness_guide_v2`.
  - It drops what the stage messages and tool descriptions already say: the writing steps, the
    materials list and the long example.
  - It gathers the rules on whose piece and whom a change favours into one section, because every
    wrong sentence of the first rows was of that kind.
  - The server's tool descriptions are unchanged.
- **Fixed prefix**, counted by `count_tokens`: 9,019 tokens (guide 3,509, ten tools 5,324, task 178);
  with v1 it was 14,284 (guide 8,774).
- **Score row** `tb-rev9-guide2-openrouter` (OpenRouter; judge v2 in a session on `claude-opus-5-5`,
  audit passed):

  | | `tb-rev9-openrouter` (guide v1) | `tb-rev9-guide2-openrouter` (guide v2) |
  | --- | --- | --- |
  | Completion | 6 of 6 | 6 of 6 |
  | First request | 15,385–16,584 | 10,116 / 10,120 |
  | Largest request | 75,957 / 76,659 | 69,783 / 69,245 |
  | Cost of the two runs | $0.167 | $0.152 |
  | M1b | 6.12 (3 of 49) | 9.52 (4 of 42) |
  | M2b | 0.833 (5 of 6) | 0.667 (4 of 6) |
  | Score | 4.33 | 4.00 |

  - Three of the four wrong sentences are in one commentary (185264271324, 23.Rxe5):
    - a line's number read as the analysis's without a source;
    - a segment written as the whole line;
    - a cause the reference does not show.
  - The fourth (184800218248, 6...b5) presents an attack that held before the move as made by it.
  - One run a game is too few to separate this from noise. The difference is one sentence and one
    cause.
- **A second run of each guide** (`tb-rev9-guide1-openrouter-2`, `tb-rev9-guide2-openrouter-2`; same
  judging, audits passed). Pooled over the two rows of each:

  | | guide v1 (2 rows) | guide v2 (2 rows) |
  | --- | --- | --- |
  | Completion | 12 of 12 | 12 of 12 |
  | Largest request | 77k | 80k |
  | Cost a row | $0.15–0.17 | $0.15 |
  | M1b | 6.3 (6 of 95) | 11.5 (10 of 87) |
  | M2b | 0.75 (9 of 12) | 0.667 (8 of 12) |
  | Score | 4.25 | 3.92 |

  - Both pairs point the same way: v2's commentaries have about twice as many wrong sentences.
  - Its added errors are the kinds v1 explains at length and v2 cut short:
    - sides misread: whose pawn d6 is; castling taking the rook, not the king, out of the centre;
    - a change written as a standing ("White -3 remaining");
    - a segment written as the whole line;
    - an attack that held before the move written as new.
  - v2 saves about 5k tokens of cached prefix a request (a cache read: about $0.00005), so its
    saving is mostly context room, not money.

## 2026-11-10 — rev. 9 back to `harness_guide_v1` (TB-D rev. 6)

**Commit:** c20b027 (the change; its score row follows it).

- **Change.** The owner chose v1 after the pooled rows: v2's wrong sentences were 11.5 a 100 against
  v1's 6.3.
  - `HARNESS_GUIDE` is `harness_guide_v1` again; v2 stays reachable with `--harness-guide`.
  - TB-D B2's 10k target is set aside. The 100k request limit holds with v1 (largest request 77k).
- **Score row:** none new. The current configuration is the one `tb-rev9-openrouter` and
  `tb-rev9-guide1-openrouter-2` scored.

## 2026-11-10 — the implementation review applied (TB-D rev. 7, §11)

**Commit:** 2bbd856 (the change; its score row follows it).

- **The review.** An independent session reviewed `agent/tb` (c20b027): READY_WITH_CORRECTIONS, two
  P1 holes in the 100k guarantee.
- **The guard on OpenRouter.** It now takes the larger of the Claude count and the usage estimate.
  The count alone was 20–28% low late in a moment, because OpenRouter keeps the thinking outside it.
  The rows above never came near a limit: their largest count was 64k.
- **Compaction:**
  - the notes re-ask is counted before it is sent;
  - the cut prefix is tried when the whole one is over;
  - the request is logged;
  - a refusal is `moment_refused`;
  - unpassed facts are marked as such.
- **The loop:** a cut answer's calls are logged as `tool_unsent`. C4's handling applies only to rev. 9
  and the Claude API, so rev. 8 and arm A replay as they ran. `pause_turn` is an error.
- **Bounds:** rev. 9 runs get a $1 cost bound by default; `score` passes 20M tokens and $1.
- **C's done criterion is pending:** no `messages.create` has run yet, since the owner uses OpenRouter
  first.
- **Tests:** the review's list was added (twelve in `test_tb_harness.py`, two in `test_tb_claude.py`).
- **Confirming runs** (`tb-rev9-reviewed-openrouter`, after the fixes): 6 of 6 moments, $0.149, the
  largest request 68,388 with the guard's size at 68,142 (`counted+usage`); no compaction.
- **Their first judging was refused.** The judge for `e118b76e` listed the file names of a folder
  outside its directory four times, though it opened none of them; under the rule the judging is
  refused. Its files and audit are kept as `attempt1` beside the new ones.
- **Re-judged** in a new session (the brief now forbids any listing outside the directory); the audit
  passed (36 calls). Row `tb-rev9-reviewed-openrouter`: M1b 6.82, M2b 0.667, score 3.83, 6/6, $0.149.
  This is within the spread of the earlier guide v1 rows (M1b 6.12 and 6.52), so the review's fixes
  left quality unchanged.


## 2026-11-10 — whose piece, and a change written as the standing (tools v11, harness rev. 10)

**Commit:** 123a53e (the change; its score row follows it).

- **What the rows showed.** The five rev. 9 rows (judge v2) hold 19 wrong sentences:
  - 6 on whose piece or whose side;
  - 3 on a change written as the standing, or with the wrong sign;
  - 2 each on a segment written as the whole line, a search number given no source, a cause not in
    the reference's lines and an old attack written as new;
  - 2 others.
  - The largest single case is the same one: four rows (rev. 8 included) give White's d6 pawn at
    184800218248-57/58 to Black.
- **The cause of the d6 case.** The line ledger named captured pieces without their owner
  (`by_black: ["pawn d6 (1)"]`). Pieces at the end were a letter whose case gave the side (`gone: ["Pd6"]`).
  The ply rows' `says` did name the owner, but the summaries the agent quotes did not.
- **Tools v11** (`src/calliope/agent/lines.py`). The ledger names each piece with its owner:
  - `captured`: `by_black: ["White's pawn d6 (1)"]`;
  - `end`: `gone: ["White pawn d6"]`, `moved_pieces: ["Black rook d6"]`;
  - the ledger's note says so.

  v10 is tagged `agent-tools-v10` (acf82b4, local until the merge) and runs from its worktree.
- **Harness rev. 10** is rev. 9 with the frame check `harness_frames_v2` (`tools/rx/frames.py`):
  - "물질 차이" and "물질은" written for a cited change are held under F1 when the standing differs.
    v1 only counted them as `ambiguous`; judge v2 marked them wrong. The reply adds how to write a
    change ("흑이 1점을 잃는다").
  - A sentence whose counts are all the proposition's number ("3점을 잃고 … 물질은 -3") is read as
    one count. v1 left it `uncheckable`, which is why the rev. 9 cases were never held.
  - `ambiguous` is still counted, so rows stay comparable.
- **The score command** defaults to rev. 10.
- **Tests:**
  - new: `tests/agent/test_sides.py`;
  - updated: `test_lt.py` (the owner names), the v11 version tests, and the frame-check stub.
- **Left as they were:**
  - a sign error with a gain verb ("백은 3점을 얻는다" for a change of -3);
  - which piece a castling moved;
  - search numbers, segments.

  These need rules of their own.
- **Score row** `tb-rev10-sides-openrouter` (bundle 94d6ca40, judged by a Claude Code session; the
  audit passed): M1b 10.64, M1s 0, M2b 0.833, score 4.0, $0.154, 6/6 moments. That is within the
  spread of the rev. 9 rows (M1b 6.12–13.33), so it shows no gain.
  - 5 of 47 sentences were wrong. None confused whose piece it was, so the owner names did their job.
  - 3 were still about material standing:
    - a change written as the difference (-5 and -2 where the standing was -4 and -1);
    - "the standing crosses over to Black" when Black was already ahead;
    - "no material change" for a line that went from 0 to -2.
  - The frame check held none of them (holds 0; F1 uncheckable 6, ambiguous 2). The model cited line
    handles directly, and the check cannot read a handle's number. Reading the cited handle's ledger
    at the ply the sentence names is the next rule to try.

## 2026-11-10 — the standing read from the cited line (harness rev. 11, frame check v3)

**Commit:** 748df86 (the change; its score row follows it).

**Why.** In judging 94d6ca40 (rev. 10), three of the five wrong sentences framed material wrongly. The
frame check held none of them:
- one cited two `material` propositions;
- the others cited a line handle with no proposition.

Two ledger field names (`standing`) were also written in the commentary. One of them was in a wrong
sentence.

**What.** Harness rev. 11 is rev. 10 with `harness_frames_v3` (`tools/rx/frames.py`). Like v2, every
rule holds only where the sentence maps to one record:
- **F1 through a handle:** a standing word or phrase with counts, citing one line handle. The line is
  read at the ply the sentence names ("6수 시점", or the last move of the line it writes, else the
  line's end). The sentence is held when its counts are the change there and not the standing.
- **F1 over several propositions:** each count is matched to the one cited `material` proposition
  of that size. 8856bf87 #2 ("-5가 되었다가 … -2로") is held with the standings -4 and -1.
- **F4 crossover:** "흑 쪽으로 넘어간다" is held when that side was already ahead at the line's start
  (a869f4f9 #4: Black was 1 up), or is not ahead at the named ply.
- **F5 no change:** "물질 변화가 없다" is held when the standing at the named ply is not the start's.
- **F6 ledger term:** `standing`, `net`, `captured` and the other field names are held in any
  sentence.
- A search's score handle counts as a line. f8ee0f37 #6 (7.Bxb5 in the explored line, 7...cxb5 in
  the search's) cites two lines, so it stays uncheckable rather than being read wrongly from one.

The score command defaults to rev. 11.

**Tests.** `tests/agent/test_frames_v3.py`. Every case is a 94d6ca40 sentence with its line's
standings; the right sentences of the same items are not held. Also updated: the revision tests in
`test_sides.py` and `test_tb_score.py`.

**Not covered.**
- A claim over two lines, which needs the search line's standings.
- 670e5617 #7: an evaluation gap called unexplained.
- f8ee0f37 #1: an existing weakness written as new.
- **Score row** `tb-rev11-frames3-openrouter` (bundle d5ea37e0, judged by a Claude Code session; the
  audit passed): M1b 5.88, M1s 0, M2b 0.667, score 4.17, $0.187, 6/6 moments.
  - 3 of 51 sentences were wrong; rev. 10 had 5 of 47. This is the lowest M1b of the rev. 9–11 rows,
    but the rev. 9 rows alone ranged 6.12–13.33, so one row does not settle it.
  - The check held one sentence: "라인 끝에서 백 물질은 -2로 내려앉는다", a change written as the
    standing (v2's rule). It was rewritten as "백은 누적 2점을 잃는다". No v3-only rule held, and no
    ledger term was written.
  - One material error was left: "물질은 다시 같아집니다" where the line stood at White +1. "같아지"
    is in no word list.
  - The other two errors were a cause the line does not show and the position after the move
    described as before it.
  - The hold's own reply still writes "(원장의 standing)", against F6.

## 2026-11-10 — whole-game commentary in three tiers (WG-D, harness rev. 12; branch `agent/wg`)

**Commit:** f657d35 (the change; its score row follows it).

**Why.** The owner asked to stop correcting the fixed moments for now and widen the commentary to
the whole game. The owner took WG-D rev. 1's recommendations on Q1–Q5, and asked for the
implementation without a review first.

**What.** Harness rev. 12 is rev. 11 with WG-D §1–§5 after the fixed moments.
- **Tiers** (`tools/rx/tiers.py`): read from `game_overview`, fetched by the harness.
  - Tier 2: the fixed moments.
  - Tier 1: every other ply graded inaccuracy, mistake or blunder, or labelled miss, brilliant or
    great.
  - Tier 0: the rest.
- **Tier 1** runs in batches of up to 8 plies, one conversation a batch:
  - The system message is `harness_tier1_v1`. The first message holds `harness_v6`'s `tier1_task`,
    the story so far and each ply's `ply` digest, fetched by the harness and logged as
    `harness_call`.
  - The tools are `detail` and `submit_commentary` only. The submission has one item a ply.
  - The gate allows only the batch's plies, and the frame check v3 runs as for tier 2.
  - A batch whose first message counts over 60k tokens is halved. A batch has 6 turns at most, no
    compaction, and 2 re-asks when nothing was accepted.
- **Tier 0:** one code sentence ("앞서 본 수순대로 진행되었다 (… 까지).") at the first tier-0 ply after
  a commented ply, when the game followed a cited line at least 2 plies past it. It is logged
  (`tier0`) and not stored or judged.
- **Logs:** `tiers_plan` (tier 1's plies, the judged sample, counts by tier), `batch_start`,
  `batch_end`, and `tiers` (coverage, ends by ply, totals by tier). The frame check's lines carry
  `tier`.
- **Measuring:**
  - `python -m tools.rx reference <set> --tier1` writes unreviewed references for each game's
    sample: the 3 tier-1 plies with the largest loss. The validation set's 12 are added.
  - `judge.bundle` adds the sample's commentaries beside the fixed moments.
  - The score row adds `rates_tier1` and `completion_tier1`; each game adds `tiers` and
    `frames_tier1`.
  - The score command defaults to rev. 12.

**Tests.** `tests/agent/test_wg.py` covers:
- the tier, batch and sample rules;
- the followed-line sentence;
- each accepted item of a batch counted;
- the gate;
- a whole run on stubs: one batch, tier 1's tools, a batch without a submission, a halved batch,
  and rev. 11 without tiers;
- the bundle's sample, the frame counts by tier, and rev. 12's messages and guide.

The score and frame tests take revision 12.

Score row: none yet. The first rev. 12 runs were stopped when the review found R2–R4 (WG-D §8),
and no row was written.

## 2026-11-10 — the review's corrections (frame check v4, WG-D rev. 2)

**Commit:** 4616cd6 (the change; its score row follows it).

**Why.** The owner asked for a review of everything since `acf82b4`, including the merged
`agent/sides`, split into parts. Four reviewers read one slice each. Their findings were
reproduced against the code, and the owner asked for them to be fixed and the runs repeated. The
findings and what was applied are in WG-D §8 (R1–R11).

**What.**
- **Frame check v4** (`harness_frames_v4`, harness rev. 12). It is v3 without v3's false holds:
  - a count written as a gain or a loss is not read as a standing, and a count of plies is no
    count;
  - F5 reads a cited proposition's own segment, and is `uncheckable` when the sentence names a
    segment's start;
  - two crossovers in one sentence are `uncheckable`;
  - F1 on a proposition holds only when the change and the standing differ in size;
  - the replies name no ledger field.

  An unknown version is refused. Rev. 11 keeps v3, as its row ran.
- **Tier 1 and tier 0:**
  - a single-subject call in a batch counts for its ply;
  - tier 0 needs a line followed by its own moves from the commented ply or the next one;
  - the `tiers` line is written on every end;
  - `tier1_refused` replaces a refusal that named tools tier 1 lacks;
  - the tier-1 guide names `agent` in the submission and drops `facts`, `definitions`,
    `judge_move` and explored lines;
  - digests are fetched once a ply.
- **Checker:**
  - the frame check's reads carry `before` (the model's call they were made for), and the checker
    pairs them ahead of it;
  - a call the server's schema refused is logged `tool_unsent` (`server_schema`).
- **Score row:**
  - `cost`, each game's `totals` and `largest_request` are tier 2's;
  - added: `cost_whole_run`, `totals_whole_run` and `judging.items_tier1`;
  - `bundle` checks its references before making a part;
  - `reference --tier1` reads every range of 200 plies;
  - `frames_tier1` keeps every submission.
- **Docs:** WG-D rev. 2 (§2–§5 corrected, §8 the review).

**Tests.** `tests/agent/test_wg_review.py`:
- v4 holds none of the five false holds, and still holds what v3 held rightly;
- v3 is unchanged;
- each tier fix;
- a batch that runs out of turns;
- the `tiers` line on a cost end;
- the checker's pairing and schema-refused calls;
- a rev. 12 row's tier-2 totals;
- the bundle's reference check;
- the row's tier-1 fields.


**Score row** `wg-rev12-openrouter` (bundle 1fc68379, two parts judged by Claude Code sessions;
both audits passed). It is the first whole-game row.
- **Tier 2:** M1b 5.88, M1s 0, M2b 0.833, score 4.33, 3 wrong of 51 sentences, $0.139, 6/6
  moments. This is within the rev. 9–11 rows' spread.
- **Tier-1 sample:** 6 plies, 0 wrong of 18 sentences, score 3.83, 6/6.
- **Tier 1 in full:** all 34 plies of both games were commented (21 and 13), in 5 batches, with no
  hold.
- **Tier 0:** 4 sentences.
- **Cost:** the whole run cost $0.256. Tier 1 cost $0.116, which is 84% of tier 2.
- **The checker:** both runs pass `check` (whole), which neither rev. 11 run did.
- **WG-D §5's done criteria:**
  - three are met: every tier-1 ply commented, tier 2 within the spread, tier 1's M1b at most
    twice tier 2's;
  - "tier 1 costs at most half of tier 2" is not met. WG-D §2 estimated $0.02 a game; the runs
    spent $0.083 and $0.033.
  - The first batch of 184800218248 ended on the guard's limit after all 8 plies were accepted.

## 2026-11-10 — tier 1 cheaper (harness rev. 13)

**Commit:** 9b9db4e (the change; its score row follows it).

**Why.** In `wg-rev12-openrouter`, tier 1 cost 84% of tier 2, against WG-D §5's half. 51–53% of
tier 1's cost went on submissions the server refused whole. 224 of their ~390 violations were one
mistake: the model wrote the handles it cited into the sentence's text ("판정은 부정확입니다
(j11)."). S3 reads such a word as neither a move, a square nor a number. Each batch then took 2–4
rounds, and each round cost $0.005–0.012 (most of it reasoning output and the cache write of a
longer conversation). Each batch also asked the model once more after its last acceptance
($0.001–0.002).

**What.** Harness rev. 13 is rev. 12 with:
- **Handles out of a tier-1 sentence's text.** Before the call is sent, a bracket holding only
  handles that the sentence cites ("(j11)", "(c47, s111)", "[b16.…]") is taken out. A square
  "(e4)", a score "(+0.37)" or an uncited name stay. The run logs `handles_stripped`. Tier 2 is as
  it was.
- **The tier-1 guide v2** (`harness_tier1_v2`): handles go in `cites` only, with a wrong and a
  right example, and each ply needs its own judgement handle.
- **A batch ends once every ply of it is accepted.** The loop sends no further request
  (`Gate.done_early`). A batch with a ply left out still gets its answer.
- The score command defaults to rev. 13. The start line records `harness_tier1` and
  `harness_tier1_lean`.

**Tests.** `tests/agent/test_wg_lean.py` covers:
- what is taken out and what stays;
- rev. 13 sends the stripped text and leaves tier 2 alone;
- a batch ends without a further answer, while rev. 12 still asks for one;
- a ply left out;
- rev. 13's versions and start line.

**Score row** `wg-rev13-openrouter` (bundle 01b80a7b, two parts judged by Claude Code sessions;
both audits passed).
- **Tier 2:** M1b 4.26, M1s 0, M2b 0.833, score 4.5, 2 wrong of 47 sentences, $0.146.
- **Tier-1 sample:** 1 wrong of 16 sentences (M1b 6.25), score 3.17, 6/6.
- **Tier 1 in full:** all 34 plies were commented, and 38 brackets of handles were taken out of
  the text.
- **Tier 0:** 6 sentences.
- **Cost:** tier 1 cost $0.079, against rev. 12's $0.116 (−32%). It is 54% of tier 2, still above
  WG-D §5's half. The whole run cost $0.225.
- **Refusals still made:** 3 of 5 batches had their first submission refused whole. What remains:
  - scores and numbers written without the handle that holds them (S3, about 45);
  - handles cited by their short name ("j7" for "j7.…"), which the server does not resolve (S2,
    about 38);
  - a ply without its own judgement (13).
- **Both runs** pass `check`.

## 2026-11-10 — short handles resolved (harness rev. 14)

**Commit:** f64412b (the change; its score row follows it).

**Why.** After rev. 13, 3 of 5 batches still had their first submission refused whole. About 38
refusals were S2, "no verified proposition ['j7', 's94']": a cite written by the handle's short
name, which the server does not resolve. The digest the model was given holds that handle in
full.

**What.** Harness rev. 14 is rev. 13 with one change. Each tier-1 ply's digest gives each handle
it writes a short name (`short_names`). A name two handles share is left out. Before a tier-1
call is sent, a cite or `states` entry written by such a name is replaced with the full handle,
from that ply's own digest (`resolve_short_handles`). A proposition's own id stays as written, and
so does a name from another ply. The run logs `handles_resolved`. Tier 2 is unchanged. The score
command defaults to rev. 14, and the start line records `harness_tier1_short_handles`.

**Tests.** `tests/agent/test_wg_short.py` covers the short names (a shared name left out), the
resolution by the ply's own digest, rev. 14 sending full handles where rev. 13 does not, and
rev. 14's versions.

**Score row** `wg-rev14-openrouter` (bundle 8504e6b3, two parts judged by Claude Code sessions;
both audits passed).
- **Tier 2:** M1b 7.84, M1s 0, M2b 0.667, score 3.83, 4 wrong of 51 sentences, $0.164. Tier 2 is
  unchanged since rev. 12, so its move from rev. 13's 4.26 is the run-to-run spread. It stays
  within the rev. 9–11 rows' range of 5.88–13.33.
- **Tier-1 sample:** 0 wrong of 18 sentences, score 3.67, 6/6.
- **Tier 1 in full:** all 34 plies were commented. 64 short cites were resolved. One batch in five
  had its first submission refused whole (rev. 13: three; rev. 12: five).
- **Cost:** tier 1 cost $0.058 (rev. 13 $0.079, rev. 12 $0.116). That is 35% of tier 2. The whole
  run cost $0.222.
- **WG-D §5's done criteria are all met in this row:**
  - every tier-1 ply was commented;
  - tier 2 is within the spread;
  - tier 1's M1b (0) is at most twice tier 2's;
  - tier 1 cost at most half of tier 2.
- The refusals left are mostly scores and numbers written without the handle that holds them
  (S3, about 27).

## 2026-11-11 — tier-1 cites completed (harness rev. 15, tier-1 guide v3)

**Commit:** 6b54767 (the change; its score row follows it).

**Why.** Rev. 14's two runs had 36 tier-1 refusals left, all S3:
- **14:** "1순위" read as the number 1. The rank claim that writes it (`[비교] 엔진의 1순위는 …`)
  was in the digest, usually under `also`, but was not cited.
- **11:** a score written with only the judgement cited. A judgement gives the played and best
  moves, not their scores. The digest shows the scores beside the judgement handle
  (`evaluation`).
- **11 others:**
  - a difference the model computed itself ("3.44점", "2.59점");
  - a mate count;
  - a move of another line, or of the game before or after;
  - a square nothing cited holds;
  - a handle written in the text that the sentence does not cite.

**What.** Harness rev. 15 is rev. 14 with two changes, both for tier 1 only.
- **Cites completed.** Each tier-1 ply's digest is read for the handles that give each score
  (`score_text`; the played and best lines first) and each rank ("N순위" in a supported claim's
  `proves`) (`digest_sources`). Before a tier-1 call is sent, a sentence that writes such a score
  or rank, under no handle it cites, gets that handle added to its `cites` (`complete_cites`).
  - This runs after rev. 14's resolution and rev. 13's stripping.
  - The added handle is checked by the server like any cite.
  - A score with no sign is matched only to a positive score.
  - The run logs `cites_completed` with the handles added.
- **Tier-1 guide v3.** v2 with a section on what a number cites:
  - a judgement holds no score;
  - a rank needs its rank claim;
  - no self-computed differences;
  - a mate count, material points, another line's move or a square needs a handle that holds it.

The score command defaults to rev. 15, and the start line records `harness_tier1_cites_completed`.
Tier 2 is unchanged.

Replayed over rev. 14's 36 refusals, completion supplies the needed handle for 23: all 14 ranks
and 9 of 11 scores. The other two scores come from a Calliope line (`x`), which the digest gives
no `score_text` for.

**Tests.** `tests/agent/test_wg_cites.py` covers:
- the digest's sources (played and best lines first; a refuted claim's rank left out);
- the completion (a handle already cited, a difference, an unsigned score of a negative);
- rev. 15 sending completed cites where rev. 14 does not;
- rev. 15's versions.

**Score row** `wg-rev15-openrouter` (bundle cc72e6ed, two parts judged by Claude Code sessions;
both audits passed).
- **Tier 2:** M1b 8.89, M1s 0, M2b 0.833, score 4.17, 4 wrong of 45 sentences, $0.217. Tier 2 is
  unchanged since rev. 12. This is within the rev. 9–11 rows' range of 5.88–13.33 (rev. 14:
  7.84).
- **Tier-1 sample:** 1 wrong of 18 sentences (M1b 5.56), score 3.0, 6/6. The wrong sentence
  places a backward pawn on b2 after the b-pawn has recaptured on c3. That is a reading of a
  board item, not a number's cite.
- **Tier 1 in full:** all 34 plies were commented. 6 refusals were left (rev. 14: 36), all S3:
  - 3: a handle written inside a bracket with a score ("(+1.33, s130)"), which rev. 13's
    stripping leaves;
  - 2: another line's move;
  - 1: a percentage taken from a claim not cited.
- **Completion and re-asks:** 9 handles were added by completion. Re-asks fell to three in five
  batches (rev. 14: four).
- **Cost:** tier 1 cost $0.047 (rev. 14 $0.058, -18%). That is 22% of tier 2. The whole run cost
  $0.264.
- **WG-D §5's done criteria still hold:**
  - every tier-1 ply was commented;
  - tier 2 is within the spread;
  - tier 1's M1b (5.56) is at most twice tier 2's (8.89);
  - tier 1 cost at most half of tier 2.

## 2026-11-11 — RV-1's corrections (harness rev. 16, frame check v5)

**Why.** The overnight review RV-1 ([`review-2026-11-11.md`](review-2026-11-11.md)) found 53
problems: 11 major, 32 minor and 10 nits. On the owner's word each was reproduced by a test, then
fixed or set aside with a reason (that document, §5).

**What.**
- **The sentence check (S3):**
  - symbols drawn as a minus (˗ ➖ ∓ ⁃ ⎯, box-drawing horizontals) or as a capture mark (× ✕ ⨯)
    are read as one (P4-1);
  - a lone Hangul jamo touching a token is a foreign letter (P4-2);
  - a null move (`--`, `0000`) is no move (P4-5);
  - a handle spelling never issued is "no handle", not "expired" (P4-8).
- **The audit and the bundle:**
  - the audit flags `..` steps and changes of directory (P6-1);
  - it reads only against the judging's own part directory (P6-6);
  - a judging is checked against the counts and reference digests the bundle fixed in
    `bundle_key.json` (P6-2);
  - no handle reaches a bundle (P6-8);
  - a run of another build than its references is not bundled (P6-9).
- **Metrics:**
  - a moment where an arm judged nothing is left out of the paired rates (P6-3);
  - M1c counts the fixed moments only (P6-7);
  - a material count over an engine line gets the line's FEN and moves in judge v2's evidence
    (P6-4);
  - the `tiers` line is written however tier 1 ends, and a tiered run that ended before tier 1
    counts its sample as asked (P5-3);
  - a row's game counts its compactions and restarts (P7-5).
- **Harness rev. 16** is rev. 15 with frame check v5 and tier 1's corrections. Earlier revisions
  run as they ran.
  - **Frame check v5** (P5-1, P5-6, P5-7, P5-8): only the spans written as gains or losses leave
    the standing's counts; "N점 더 앞선다" is a change; a written move is matched as a whole
    token; "강제" is no grade word.
  - **Tier 1:** its story holds every accepted ply outside the batch (P5-2). It refuses tools it
    does not offer (P5-5), rewrites normalized arguments (P5-9), and keeps a bracketed square
    (P5-10).
  - **Tier 0:** it needs the line to start at the commented ply or the next one (P5-4).
  - The score command defaults to rev. 16, and the start line records `harness_reviewed`.
- **Before Test 2:**
  - a Test run is held to the frozen guide, effort, cost bound and commit (P6-5);
  - `batch` passes the revision, model, guide, effort and cost to each run (P6-12).
- **The server:**
  - a body that is not valid Unicode is a 400 (P3-2);
  - ply 0 is refused by the shared range rule (P3-4);
  - a schema pattern's `$` is the string's end (P3-5).
- **The documents (P7):**
  - the status record points to this log from ST on;
  - the READMEs state TB-D P4's process;
  - TB-D's C2, P2 and C5 are corrected, and §5 is marked replaced;
  - WG-D's tier-2 rows name the frame check;
  - the index rows are updated;
  - each entry here names its commit.

**For the owner:** P4-3 (how a Black mate is written) and P4-4 (a spaced "... Rxe3").

**Tests.** `tests/agent/test_rv1_checker.py`, `test_rv1_scoring.py`, `test_rv1_metrics.py`,
`test_rv1_harness.py` and `test_rv1_rest.py`, one or more for each fix.

**Suite.** 2,235 passed. The only failures are the known environment ones (`test_digest`'s full
view; `test_calibrate_curve`, no zstd). Six revision tests failed in the full run because
`score.py` was edited while the suite ran (`inspect.getsource` read the shifted file). Rerun after
the edit, all 75 tests of those files pass.

**Score row** `rv1-rev16-openrouter` (bundle e7e21545, two parts judged by Claude Code sessions;
both audits passed under the new P6-1 and P6-6 rules).
- **Tier 2:** M1b 13.04, M1s 0, M2b 0.667, score 3.67, 6 wrong of 46 sentences, $0.147. That is
  inside the rev. 9–11 rows' range of 5.88–13.33, but at its top (rev. 15: 8.89). Frame check v5
  held 2 sentences in tier 2 and none in tier 1.
- **Tier-1 sample:** 0 wrong of 18 sentences, score 3.5, 6/6.
- **Tier 1 in full:** all 34 plies were commented, with 8 tier-0 sentences.
- **Cost:** tier 1 cost $0.044 (rev. 15 $0.047), 30% of tier 2. The whole run cost $0.192.
- **Compactions:** one compaction and one restart, in 185264271324 (P7-5's new field).
- **WG-D §5's done criteria hold:** full tier-1 coverage, tier 2 within the spread, tier 1's M1b
  (0) at most twice tier 2's, and tier 1 at most half of tier 2's cost.

**Re-measured** (`rv1-rev16b-openrouter`, bundle ff09b62d, the same code at afbe926; both audits
passed). Part 1's first judging was voided:
- **Why voided:** its audit flagged a `\` inside a Python string (`'references\'`) as a UNC path,
  though the script only globbed `references/*.json` inside its directory.
- **What was kept:** the first judge's files are under `rx-judging/void/ff09b62d-part01-first/`,
  and its audit is kept as `audit-part01-first-voided.json`.
- **The retry:** a fresh judge judged part 1 again.

The rule itself is RX2's and is still open: a `\` should count only when it starts a token.

Results against rev. 16's first row:
- **Tier 2:** M1b 6.25 (rev. 16's first row 13.04), M1s 0, M2b 0.833, score 4.17, 3 wrong of 48
  sentences, $0.220. The two rows straddle the rev. 9–11 range, which puts the first row's 13.04
  within the run-to-run spread.
- **Tier-1 sample:** 0 wrong of 18 again, score 3.0.
- **Tier 1:** all 34 plies; $0.050, 23% of tier 2. The whole run cost $0.270.
- **Compactions:** three compactions and three restarts over the two games.

## 2026-11-11 — the audit's UNC rule narrowed

**Why.** The audit of ff09b62d part 1 failed on `.replace('references\','')`, a `\` inside a
Python string in a script that only globbed `references/*.json` inside its directory. RX2's rule
read any `\` in a command that lists or walks as a UNC path, so a judge writing a backslash in a
string voided its judging (re-judged, as the entry above says).

**What.** `OUTWARD` counts a `\` only when it starts a token (at the start, or after a space, a
quote, `=` or `(`) and a name follows: `\server\share`, `\wsl$`, `'\nas\x'`. A `\` inside a
string is none. The rule is narrower than before, so an audit that passed under it still passes.
Replayed, the voided transcript now passes.

**Tests.** `tests/agent/test_rv1_scoring.py`: the voided judge's command passes, and three UNC
listings are still flagged. No score row: the harness is unchanged, and the audit only reads
transcripts.

## 2026-11-11 — network errors retried (the eight-game run)

**Why.** Rev. 16 was run once on all eight train and validation games, four at a time. Four of the
eight runs ended on a single network error, with no retry:
- an SSL EOF in train rapid and train fourth;
- a connection reset in 185264271324;
- a failed DNS lookup in 184800218248.

The request child marked only an answer cut short as `transport`, the kind the parent retries. A
`URLError` before the answer (a reset, an SSL EOF, a DNS failure) came back as a plain error and
ended the run. Those four runs cost $0.17 together.

**What.** The child marks a `URLError` or `OSError` as `transport`. Both clients retry through
`with_retries`: a transport error twice (after 2 s, then 10 s), and a timeout once, as before (its
wait is long). The harness is unchanged.

**Tests.** `tests/agent/test_hs.py`:
- a refused connection comes back as `transport`;
- `complete` retries a transport error twice and a timeout once.

## 2026-11-11 — tier 2's rewrites (harness rev. 17)

**Why.** In the eight-game survey, tier 2 had 54 refused submissions against 25 accepted, while
tier 1 had 4 refusals in 96 plies. What the model sent to tier 2:
- `agent: null`;
- short cites (`j1`, `x17`), which also bring "no proposition" and "no judgement" with them;
- a comparison (`k`) or fact (`f`) handle cited alone;
- handles written in the text;
- scores and ranks without the handle that gives them.

Rev. 13–15 fixed all of this for tier 1 only.

**What.** Harness rev. 17 is rev. 16 with one change. Before a tier-2 `submit_commentary` is sent,
the harness:
- sets a missing or malformed `agent` to the commentator;
- resolves a short cite from the handles this moment's answers wrote (a name two handles share is
  left as written);
- drops a lone `k` or `f` handle from `cites` and `states`;
- takes cited handles out of the text (a bracketed square stays);
- cites a score or rank a `ply` answer of the game gives by its handle (rev. 15's completion).

It logs `tier2_rewrites`. Tier 1 is unchanged. The score command defaults to rev. 17, and the
start line records `harness_tier2_lean`.

**Tests.** `tests/agent/test_tier2_lean.py`:
- a tier-2 submission rewritten under rev. 17 and sent as written under rev. 16;
- a shared short name never resolved;
- rev. 17's versions.

**Score row** `tier2-rev17-openrouter` (bundle 24a11530, two parts judged by Claude Code sessions;
both audits passed).
- **Tier 2:** M1b 6.25, M1s 0, M2b 0.833, score 4.33, 3 wrong of 48 sentences, $0.145. Rev. 16's
  two rows gave 13.04 and 6.25.
- **Tier-2 refusals:** in the two games, 9 refused submissions against 6 accepted (rev. 16: 12
  against 6). The refusals for `agent`, short handles and lone `k` handles are gone. The rewrites
  set `agent` 16 times, resolved 4 short cites, dropped 9 `k` handles and completed 10 cites.
- **What is left:** mostly standings and ply counts that no cited proposition writes ("흑이 1점
  앞선다", "6수 라인 끝에서 백이 2점"). A material proposition gives the change, not the standing.
  Allowing a cited line's ledger standing would be a server rule (S3), so it is left for the owner.
- **Tier-1 sample:** 0 wrong of 17 sentences (1 doubtful), score 2.83. Tier 1 cost $0.047.
- **The whole run** cost $0.193.

## 2026-11-11 — the survey's kinds (harness rev. 18, frame check v6, guides v3 and v4)

**Why.** The eight-game survey ([`rx-evidence/eight-game-survey-2026-11-11.md`](rx-evidence/eight-game-survey-2026-11-11.md))
found six new kinds of wrong sentence. Rev. 17's row added one more of kind E: a Black move's
rank read the wrong way round. The kinds:
- A: an exclusive claim from one line;
- B: a defence miscounted, or a pin said to void it;
- C: material denied against the cited comparison;
- D: a segment's end read as the line's end;
- E: a rank counted from a partial list;
- F: check direction reversed.

**What.** Harness rev. 18 is rev. 17 with:
- **Frame check v6:** v5 with two rules.
  - **F7:** a sentence that denies material ("물질 손실이 아니라", "물질 셈으로 비교할 수 없",
    "얻은 것이 없") while it cites a supported comparison claim whose finding counts material
    (best or played delta not 0). The cited claims are read through `detail` (`claims_needed`).
  - **F8:** a rank from the third down that the sentence counted itself ("셋째 후보", "3위",
    "4번째 후보"). Only the rank claims give a rank, and they name the first and second.
- **The tier-2 guide `harness_guide_v3` and the tier-1 guide `harness_tier1_v4`:** v1 and v3 with
  a section on all six kinds. A sentence should:
  - use an exclusive word only with the legal moves or a claim behind it;
  - leave a counted comparison's material undenied;
  - read a line's end at its PV's end;
  - take ranks from rank claims only, remembering that a lower score is better for Black;
  - count defences and pins as the board items do;
  - check which side gives check.
- **The tier-2 guide is now chosen by revision** (`guide_of`): v3 from rev. 18, v1 before. A
  `--harness-guide` flag still wins.

The score command defaults to rev. 18.

**A bug caught on the way.** `run.py` already had a `guide_of(arm)`, and importing the harness's
under the same name inside the run function would have shadowed it. Ruff flagged the shadowing
(F823). The harness's is imported as `harness_guide_of`.

**Tests.** `tests/agent/test_survey_rules.py`:
- F7 by handle and by explicit claim (v5 leaves it);
- F7 left alone with no material comparison cited;
- F8's ranks against ply counts and words like 위치 and 위협;
- rev. 18's versions and guides.

**Score row** `survey-rev18-openrouter` (bundle f34a7bba, two parts judged by Claude Code
sessions; both audits passed).
- **Tier 2:** M1b 4.08, M1s 0, M2b 0.667, score 3.83, 2 wrong of 49 sentences, $0.181. This is the
  lowest tier-2 rate so far (rev. 17 6.25; rev. 16 13.04 and 6.25), but two games cannot separate
  it from the spread.
  - The wrong sentences are known kinds: an old attack written as new, and a change written as
    the standing.
  - No sentence of kinds A–F was judged wrong.
  - F7 and F8 held nothing in either run, so the guides, not the checks, are what changed the
    writing, if anything did.
- **Tier-1 sample:** 1 wrong of 18 sentences (M1b 5.56), score 3.0. It is the backward-b2-pawn
  sentence at 185264271324-25 again: the same mistake as rev. 15's row, a board item read after
  the recapture.
- **Tier-2 refusals:** 11 against 7 accepted (rev. 17: 9 against 6).
- **Cost:** tier 1 $0.052. The whole run cost $0.233.

## 2026-11-15 — a writing turn of its own (harness rev. 19; kept and merged 2026-11-24)

Unattended work while the owner was away; the owner chose the direction beforehand ("결정은 추천대로":
classify the wrong sentences, try a separate writing turn, try S3's standing on a branch only).

**Why.** [`rx-evidence/rev19-wrong-sentence-causes.md`](rx-evidence/rev19-wrong-sentence-causes.md)
classifies the 59 sentences judged wrong or doubtful in the eleven judgings of revs. 14–18:
- 37 (63%) restate wrongly a fact that their own cited evidence held in structured form: standing
  and change mixed up (12), a board item read at the wrong time (9), a relation that held before the
  move written as made by it (7), a segment written as the analysis line (3), a side swapped (4), a
  rank read the wrong way (2);
- 16 (27%) give a mechanism the data does not hold (an invented pin, "forced", "not material");
- 6 (10%) add something unsupported.

Reading the run logs of 13 of them showed that most were already in the facts answer the harness
judge passed; the submit step copied them. The writer has the whole facts conversation, raw tool
answers included, and the facts answer's prose is checked only where a claim backs it.

**What.** Harness rev. 19 is rev. 18 with:
- **A writing turn of its own.** After the facts step, the moment's conversation is rebuilt: the
  system message, the story, and one `write` message (`harness_v7`) holding the moment's `ply`
  answer (fetched by the harness), the facts answer as a draft, and the checked claims as code
  writes them (`render_checked`): a line's standing at its start and end apart from its change,
  its last move, a square's attackers and defenders "at the record's position, not when they
  began", a ranking in order for the mover, a score's side. The writer is offered `detail` and
  `submit_commentary` only (the gate refuses others and logs `tool_unsent` with `writer`). Its
  rules: copy numbers from the checked lines; standing is not change; a line ends at its last move;
  drop a relation only the draft states (defence, pin, blockade, "made by this move") unless a cited
  proposition states it; every sentence cites a proposition.
- **S3's standing (the owner's open question of rev. 17, trialled here).** With
  `CALLIOPE_STANDING_NUMBERS=1` the server lets a `material` proposition also allow the standing
  (White minus Black) at its segment's two ends (`propositions.standing_integers`). The runner sets
  it for rev. 19 only and never passes it on from its own environment; the start line records
  `harness_writer` and `server_standing_numbers`.
- **Not done: a 3-sample vote on the decisive cause.** The wrong causes recur across runs of the
  same moment (the 29...a5 pin story in 3 of 11 judgings, "6...c5 removed b5's defence" in 4), so a
  majority of three samples would cut such an error only from about 0.36 to 0.30, for three times the
  facts step's cost.

**Trials** (OpenRouter, the score command's two games, not judged):
- First: 4 of 6 moments unsubmitted. Without the `ply` answer the writer had no judgement handle for
  the subject's own proposition. Fixed by giving it the answer (18974e9).
- Second: 6 of 6 submitted; tier-2 refusals 22 against rev. 18's 11. S3 number refusals fell from 40
  to 15, but 14 sentences cited nothing (rev. 18: 1). Fixed by the rule above (715fccb).
- Third: 6 of 6 submitted; 16 refusals (13 S3 numbers, 12 S3 moves, 8 attack or defence
  propositions the server refused, such as "no piece on c3", 2 S2). Cost $0.229.

**Tests.** `tests/agent/test_rev19_writer.py`: the writer's conversation (no tool answers, the
`write` message with the digest, the offered tools); a refused tool; rev. 18 unchanged;
`render_checked`; `standing_integers` off and on; rev. 19's versions and start line.

**A bug caught by the 8-game batch.** A compaction inside the writing turn sent every tool, and the
Claude API refused the writer's thinking blocks, which are bound to the tools they were made with
(HTTP 400, run `01M7DF9S4C6MQ592HA8P5KH005`). Compaction now offers the writer's tools (f1be5c9);
the game was run again.

**Measurement** (Claude API, `claude-haiku-5-5`, the eight train and validation games, one run
each, the survey's bounds; `python -m tools.rx.batch`). Rev. 18 ran twice to show the spread between
two passes of the same revision. From the logs:

| | rev. 19 | rev. 18 (a) | rev. 18 (b) |
| --- | --- | --- | --- |
| Tier-2 moments submitted | 24 of 24 | 24 of 24 | 23 of 24 |
| Tier-2 refused submissions | 44 | 41 | 49 |
| Cost of the pass | $0.959 | $0.763 | $0.828 |
| Bundle (judge v2, 8 parts) | `b9505a57` (48 items) | `bfdeec9a` (48) | `ab949ae3` (47) |

On the Claude API the writer's refusals are within rev. 18's spread, unlike the OpenRouter trials;
rev. 19 costs about 20% more (the writing turn's own requests). The whole night's API spend was
$3.44 ($0.74 OpenRouter, $2.70 Claude API, including a run cut by the machine's restart).

**Judging (2026-11-24).** The 24 parts were judged by judge v2, each in a fresh **headless Claude
Code session** (`claude -p "Read judge_v2.md in this directory and do exactly what it says."
--model claude-opus-5-5`, tools Read, Write, Edit and Bash, run with the part as its working
directory). This replaces opening each session in the app: a headless session needs no folder
trust. The sessions ran on the owner's claude.ai login (`apiKeySource: none`), not the Claude API,
so this is not the API judge the owner declined (`judge_v2r`, P2 above). Each session's JSON Lines
transcript was zipped and audited as an exported one (`python -m tools.rx audit`); the session ran
on the default config directory, so its own `tool-results` path is the one `own_dirs` knows. The
owner agreed to the method (2026-11-24).

Three judgings failed their audit and were discarded before any join; each part was judged again
in a new session, and every part's audit then passed:
- `b9505a57` part 1: the session ran under the Orca profile's config directory, and the judge
  read its own `tool-results` file there, which `own_dirs` does not know.
- `bfdeec9a` parts 1 and 7: the judge wrote a scratch output to a parent directory
  (`../../../scratch_out.txt`, `../../_tmp_out.txt`), read it back and removed it. Nothing outside
  its directory was read.

**Score rows** `m8-rev19-claude`, `m8-rev18a-claude`, `m8-rev18b-claude` (`score finish` from
pending files written from each bundle's key and batch log):

| | rev. 19 | rev. 18 (a) | rev. 18 (b) |
| --- | --- | --- | --- |
| Tier 2 M1b (wrong per 100) | **6.19** (12 of 194) | 9.18 (18 of 196) | 7.25 (14 of 193) |
| Tier 2 M2b (decisive causes explained) | 0.826 | **0.870** | 0.739 |
| Tier 2 score | 4.25 | 4.08 | 4.22 |
| Tier 1 M1b (sample, 24 plies) | 0.0 (70 sentences) | 0.0 (71) | 4.35 (69) |

**Reading.** Rev. 19 has the lowest tier-2 M1b, below both rev. 18 passes, but its M2b is 4.4 points
below rev. 18 (a)'s, so the rule set above (no lower M2b) is not met as written. Neither gap reaches
RX0-D §7's bar (2 per 100 for M1b, 10 points for M2b): rev. 19 against rev. 18 (b) is 1.06 per 100,
while the two rev. 18 passes differ by 1.93 per 100 and 13 points. The difference is within the
spread of one revision run twice. The owner chose to run rev. 19 again to see its own spread.

**Rev. 19's second pass (2026-11-24).** The same batch (`m8-rev19b-claude`, the first pass's bounds,
at 61bb916; a first start was stopped by the owner after four cut runs, $0.23, none judged), all
eight runs `done`, $0.93. Bundle `54fa1a41` (48 items, 8 parts), judged as above; all eight audits
passed at the first judging. **Score row** `m8-rev19b-claude`:

| | rev. 19 (a) | rev. 19 (b) | rev. 18 (a) | rev. 18 (b) |
| --- | --- | --- | --- | --- |
| Tier 2 M1b | 6.19 (12 of 194) | **4.64** (9 of 194) | 9.18 (18 of 196) | 7.25 (14 of 193) |
| Tier 2 M2b | 0.826 | 0.826 | 0.870 | 0.739 |
| Tier 2 score | 4.25 | 4.21 | 4.08 | 4.22 |
| Tier 1 M1b | 0.0 (70) | 0.0 (67) | 0.0 (71) | 4.35 (69) |
| Cost of the pass | $0.959 | $0.928 | $0.763 | $0.828 |

**Reading.** Both rev. 19 passes are below both rev. 18 passes on tier-2 M1b. Pooled, rev. 19 has
21 wrong of 388 sentences (5.41 per 100) against rev. 18's 32 of 389 (8.23), a gap of 2.8 per 100,
above RX0-D §7's bar of 2. M2b is 0.826 in both rev. 19 passes against rev. 18's 0.870 and 0.739
(mean 0.804): not lower on the mean, lower than one rev. 18 pass. The gap is not firm: as
independent sentences, 21 of 388 against 32 of 389 gives z ≈ 1.56 (p ≈ 0.12, two-sided), and
sentences of one commentary are not independent. Rev. 19 costs about 20% more a pass.

**Decision (owner, 2026-11-24): rev. 19 kept** and merged into `main`; the score command's default
revision is now 19 (`tools/rx/score.py`, `test_tb_score.py`).

## 2026-11-24 — AI commentary from the local web app; Windows (PR #166, merged 2026-11-27)

**Commit:** 64aab5e and six review fixes (5a5a1e8 … 0190f39); merged as 8495a08. Entry written after
the merge (2026-11-27); the PR carried none.

**Why.** The commentary harness ran only from the RX runner (`python -m tools.rx …`) in WSL; the
local web app (`tools/serve` and the viewer) could only show a commentary stored beforehand. The
server needed `fcntl`, so it did not start on Windows at all.

**What.**
- **Commentary jobs in `tools/serve`** (`tools/serve/commentary.py`). After a game's analysis, the
  viewer's AI commentary panel offers 「AI 해설 생성」 and 「해설 중단」. The server runs the
  three-tier Korean harness on the analysed game: tier-2 moments chosen by grade
  (`MOMENT_PRIORITY`), default revision 19 at the time (20 since PR #167), model
  `claude-haiku-5-5` with `ANTHROPIC_API_KEY` or `anthropic/claude-haiku-5.5` with
  `OPENROUTER_API_KEY`. The job's progress and the stored commentary are served on
  `/api/games/<key>/commentary/job` and `/commentary/cancel`. Options: `--model`, `--cost-limit`
  (default $1, a stop checked between requests), `--env-file`, `--no-commentary`,
  `--allow-host`, `--open`.
- **The HTTP server** (`calliope.server.web`) checks `Host` and `Origin` against the bound host and
  `--allow-host` before a commentary POST (start or cancel), since those spend API money. It drains a request's unread body before closing, so Windows
  sends no TCP reset.
- **Windows** (`calliope.server.files`, `cache`). File locks use `LockFileEx` where `fcntl` is
  missing. Paths go through `long_path` (extended-length paths past `MAX_PATH`). Replacing a file
  retries a sharing violation. Private data directories get an owner-only DACL (`0o700` on POSIX).
- **The RX runner.** A request can be cancelled (`ModelCancelled`, a `cancel_event` through the
  request child). The harness judge is not asked again once its first answer has spent the cost
  left under the bound (`cost_left`, TB-D B5). Numbered SAN counts from the game's own starting
  position (a FEN start at a later move or with Black to move). `tools/mcp` takes `--root-fen`
  (ply-cache root overrides) for the web app's games.

**Tests.** `tests/server/test_serve_commentary.py`, `test_commentary_jobs_web.py`,
`tests/viewer/test_viewer_commentary_job.py` with `check_commentary_job.js`, and updates to the
server, agent and viewer tests (`test_jobs.py`, `test_concurrency.py`, `test_games.py`, …).

**No score row of its own.** The harness's text and tools are unchanged. The runner's changes
(cancellation, `cost_left`, numbered SAN from the starting position) are inside rev. 20's rows
`rev20-codes-claude` and `m8-rev20-claude`, measured at 8fa4a70, which contains 8495a08. None of
the eight score games starts from a FEN, and no judge retry in those rows was cut by `cost_left`
(each run's spend stayed under its $1 bound).

## 2026-11-27 — code-only citations and lightweight submission (harness rev. 20)

**Commit:** e497b9c … 8fa4a70 (the change and eight review rounds), f5d073f (the default and the
score rows); merged as ebaeac4. Both score rows were measured at 8fa4a70. Their `commit` was written
as `null` and filled in afterwards. The runs carry b6d814f's writer prompt, and their logs end at
15:45 and 17:49–18:03 KST, between 8fa4a70 (14:47) and f5d073f (18:37).

**Why.** Under rev. 19 (`claude-haiku-5-5`, `effort="medium"`), the model spends extra output tokens
and retries writing full `propositions` JSON blocks, `agent`/`game`/`states` boilerplate, and
failing standalone `f`/`k` handles or move-vs-score citation pairs. Keeping `sentences.py` S3 rules
untouched, Phase 1 moves citation construction to server-issued atomic codes (`b`, `m`) and minimal
code-only submissions (`cites` + `text` + `class` only).

**What.**
- **Atomic `m` (material ledger) & `b` (board/facts) handles.** `src/calliope/agent/handles.py`
  and `record.py` add `m` (`material`, keyed with ply `origins`). `session.py` serves per-side
  `m` handles on `explore` (`ledger.ref` and `ledger.side_refs`) and `compare_lines`
  (`material_ref` and `material_refs`), atomic `b` handles on non-empty `squares` entries (with
  canonical `changed_by_move`-free items) and `facts()["citable"]`, and persists `m` handle
  `origins` in `record["sources"]` so commentary deduplication (`_content_key`) and
  `tools/rx/evidence.py` distinguish same-move lines with different search vs agent provenance.
  `tools/rx/metrics.py` (`requested()`) matches `material` (`m`) and `facts_tree` `board_item` (`b`)
  handles for `on_request` coverage metrics.
- **Frame check v7 & harness rev. 20 (`harness_v8`, `harness_guide_v4`, `harness_tier1_v5`).**
  `tools/rx/frames.py` (`FRAMES_V7`) resolves cited `m` and direct `j` handles per sentence with
  isolated ledgers for F1/F3/F4/F5, segment-level grouping when both per-side `m` handles are cited
  together, and segment-scoped `_search_backed`. `tools/rx/harness.py` serves stripped
  `submit_commentary` schemas (`_codes_only_tools`), renders checked evidence with short codes,
  per-side `m` codes, standalone `score` origin labels, carried-over `facts().citable` board
  facts, position-exact square refs, citable piece descriptions, and move refs on searched
  candidates, resolves short handles on `submit_commentary`/`detail`, drops lone `f`/`k` cites,
  auto-injects `game`, `agent`, and non-colliding ply `j` handles, and resolves `m` citations in
  Tier 0 follow-ups.
- **Default promotion (`tools/serve`, `tools/rx/score`).** `DEFAULT_HARNESS_REVISION` in
  `tools/serve/commentary.py` and the default `--harness-revision` in `tools/rx/score.py` are
  promoted from `19` to `20` (with `--harness-revision 19` retained as fallback) and
  `CALLIOPE_STANDING_NUMBERS=1` gating per revision.

**Tests.** `tests/agent/test_rev20_codes.py`, `tests/agent/test_tb_score.py`,
`tests/agent/test_survey_rules.py`, and `tests/server/test_serve_commentary.py` verify atomic
`b`/`m` handles, per-side `m` S3 verification, provenance isolation, `FRAMES_V7`, `evidence`
rendering, `metrics.requested`, `Gate` rewrites/carry-over, Tier 0 `m` resolution, default
revision `20`, and `--harness-revision 19` fallback.

**Measurement & judging (2026-11-27).**
- **2-game dev score row (`rev20-codes-claude`):** Validation games `184800218248` and `185264271324`,
  Claude API `claude-haiku-5-5` (`effort="medium"`), bundle `140f2324` (11 items across 2 parts;
  `185264271324` Tier 1 ply `28` ended `left_out`), judged by `judge_v2` via headless Windows Claude
  Code (`claude-opus-5-5`); both audits passed on the first judging (`passed: true`). Tier 2: `6/6`
  completed, `M1b 2.27` (1 of 44), `M1s 0.0`, `M2b 0.667`, `score 4.33`, cost `$0.11216`. Tier 1
  sample: `5/6`, `M1b 0.0` (15 sentences), `score 3.40`, whole-run cost `$0.16850`.
- **8-game promotion batch (`m8-rev20-claude`):** `python -m tools.rx.batch` across the eight train
  and validation games (`hung`, `rapid`, `fresh`, `fourth`, `184800218248`, `185264271324`,
  `185371835722`, `185922072242`), one run each (`turns=90`, `tool_calls=150`, `tokens=20000000`,
  `cost=1.0`, `run_seconds=2700`, `--workers 4`), `claude-haiku-5-5` (`effort="medium"`). All eight
  runs finished `whole: true` and `end: "done"` (`24/24` Tier 2, `96/96` Tier 1, `1` compaction,
  `1` restart, `235` Tier 2 turns / `271` total turns). Bundle `97ef7175` (48 items, 8 parts) was
  judged by `judge_v2` (`claude-opus-5-5`); all eight audits passed on the first judging:

| | rev. 20 | rev. 19 (a) | rev. 19 (b) | rev. 18 (a) | rev. 18 (b) |
| --- | --- | --- | --- | --- | --- |
| Tier 2 completed | 24 of 24 | 24 of 24 | 24 of 24 | 24 of 24 | 23 of 24 |
| Tier 2 M1b (wrong per 100) | **4.57** (8 of 175) | 6.19 (12 of 194) | 4.64 (9 of 194) | 9.18 (18 of 196) | 7.25 (14 of 193) |
| Tier 2 M1s (search_only per 100) | 0.57 | 0.52 | **0.0** | 0.51 | 0.52 |
| Tier 2 M2b (decisive causes explained) | **0.870** | 0.826 | 0.826 | **0.870** | 0.739 |
| Tier 2 score | **4.33** | 4.25 | 4.21 | 4.08 | 4.22 |
| Tier 1 M1b (sample, 24 plies) | 3.03 (2 of 66) | **0.0** (70) | **0.0** (67) | **0.0** (71) | 4.35 (3 of 69) |
| Tier 1 score (sample) | **3.12** | 3.04 | 2.96 | 3.08 | 3.04 |
| Tier 2 cost | **$0.528** | $0.814 | $0.796 | $0.629 | $0.684 |
| Whole-run cost | **$0.672** | $0.958 | $0.928 | $0.763 | $0.828 |

Rev. 20 cuts Tier 2 cost by ~34% and whole-run cost by ~28–30% vs rev. 19 (`$0.52832` vs `$0.796`–`$0.814`,
`$0.67184` vs `$0.928`–`$0.958`) with fewer compactions (`1` vs `5`–`6`), highest Tier 2 `score` (`4.33`),
lowest Tier 2 `M1b` (`4.57`), and highest-tied `M2b` (`0.870`). Remaining Tier 2 errors are led by
unsourced `search`-extended lines (`source`, 3 of 8).

**Decision (owner, 2026-11-27): rev. 20 kept** and merged into `main`; the default harness revision is
now `20` (`tools/rx/score.py`, `tools/serve/commentary.py`, `tests/agent/test_tb_score.py`,
`tests/agent/test_survey_rules.py`, `tests/server/test_serve_commentary.py`).

## 2026-11-27 — the run's waits: no token count under a bound, summaries prewarmed

**Why.** One rev. 20 run of train `hung` (`01M8EC0KHXE71AZKE69GGCGM4W`, Claude API, $0.084) took
615 s:

| Part | Time | Share |
| --- | --- | --- |
| The model's answers (facts 203 s, writer 153 s, tier 1 93 s) | 449 s | 73% |
| The harness judge | 41 s | 7% |
| The guard's `count_tokens` (37 requests, 1.6 s each) | 61 s | 10% |
| Server tools, of which `game_overview` 39 s | 49 s | 8% |

A model answer's time is about 1.8 s plus its output tokens at about 200 a second (85% of the
model's time, over rev. 20's eight runs too). The first `game_overview` replayed every cached ply
(71 plies, 39 s; 105 s for the 145-ply game in `m8-rev20-claude`) for a summary of each. Neither
wait changes what the model is sent or answered.

**What.**
- **The guard's bound** (`tools/rx/guard.py`), **on by default** (the owner, 2026-11-27, below;
  `CALLIOPE_GUARD_BOUND=0` counts every request as before). On the Claude API only, `check` skips
  the count when an upper bound is under 80k (`how: "bounded"`). The bound applies only when the request extends
  the last one checked and answered: the same messages before it (their digest) and the same tools.
  That answer's usage must also hold both its input and its output tokens: the adapter marks an
  absent count (`usage_missing`, `tools/rx/claude.py`) instead of reading it as 0. The bound is
  the larger of the last request's size (counted or bounded) and the answer's total input, plus the
  answer's output tokens, plus the new messages' UTF-8 bytes, plus 50 a new message and 1,000 of
  margin. Under 80k the counted verdict is `send` too, so wherever the bound is not under the count
  the verdicts are the counted ones.
  - The old path stays for a request asked through `size` alone (compaction, a batch's split), for
    a new moment, and for OpenRouter (`counted+usage`: its usage does not stand for the Claude count).
  - The bound is measured, not proven. It reads the internal messages, while the count is of the
    converted request (blocks merged, the system lifted). Replayed over 1,460 counted requests of
    earlier Haiku 5.5 runs, the first form of the bound (without the allowance, the margin and the
    floor) was never under the count, its tightest gap 144 tokens, and it fell under 80k for 93% of
    them. Outside that sample (another model, other thinking or tool data) it may be under.
  - B4's 100k is TB-D's guarantee, so re-review R1 made the bound opt-in and left the default to
    the owner, who made it the default (below).
  - The score row's `largest_counted` leaves out `bounded` lines (`tools/rx/score.py`).
- **Summaries prewarmed** (`Session.prewarm`, on in `tools/mcp`; `--no-prewarm`). A held game
  (by `open_game`, or by a work tool on a game an earlier process opened: the RX runner calls no
  `open_game`) is queued once a process, by `_hold` or a later work tool's `game`. One daemon worker
  summarizes the queued games' cached plies in turn: the summaries `game_overview` reads
  (`_summary`). Nothing is analysed.
  - A game is queued only once the engine's build exists. Queueing never starts or waits for the
    engine, so a tool that needs none (`facts`) is never delayed or failed by it. The worker keys
    and records with that build and never starts an engine, even after `close`.
  - The queue holds a game's key and parsed moves, not its work state, and at most 4 games, the
    oldest dropped. Eviction takes a game out of the queue and its mark. A game over the game path's
    600 plies is not queued.
  - Each queued game carries the number of the hold it was queued for. Evicted, or evicted and held
    again, its running prewarm stops at the next ply, and the new hold queues its own.
  - A lock a game keeps the worker and `game_overview` from replaying one ply twice. It exists only
    while the game is queued, prewarmed or worked on, so an overview of an unheld game takes none.
    It is dropped once neither its mark nor the worker uses it: an evicted game being worked on
    keeps the same lock until the worker leaves it. Under the lock, the files' digests are read
    again before a kept summary is accepted.
  - `close` asks the worker and the jobs to stop at once, within one deadline.

**Review (Codex, 2026-11-27): NOT_READY**, on 7681853. Seven findings:
- F1 (blocker): an absent usage count read as 0 could seed a low bound. Fixed: `usage_missing`, and
  the last request's size as the floor.
- F2: OpenRouter's usage does not stand for the Claude count. Fixed: the bound is for the Claude API
  only.
- F3: `game_overview`, waiting for the lock, could accept a summary of files another process
  replaced meanwhile. Fixed: the digests are read again under the lock.
- F4: a prewarm past `close`'s wait could start the engine. Fixed: the build is taken at queueing,
  and one deadline covers the worker and the jobs.
- F5: a thread a game, eviction ignored, games over 600 plies walked. Fixed: one worker and a queue,
  evicted games dropped, long games skipped.
- F6: a first `ply` and the prewarm can replay the same cold ply at once, and the prewarm's pairs
  take places in the kept-pair LRU (64). Not fixed: it is a duplicated replay, no wrong answer, and
  coalescing it belongs to the ply cache.
- F7: tests at the boundaries. Fixed with the tests below.

**Re-review (Codex, 2026-11-27): NOT_READY**, on d3d3991. F2, F3 and F4 were resolved, F1 and F5
partly, F6 deferred, F7 mostly resolved. New findings:
- R1 (a blocker while B4's 100k is the contract): the bound is still a heuristic. Fixed: it is
  opt-in, and the default is the owner's decision.
- N1 (blocker): with the prewarm on, holding a game took the engine build, so `facts` on a game an
  earlier process opened failed when the engine could not start. Fixed: a game is queued only
  once a build exists.
- N2: the queue kept evicted games, with their work state, past the open-games limit. Fixed: key
  and moves only, at most 4, and pruned on eviction.
- N3 (nit): the entry promised unchanged verdicts without saying where. Fixed above.

**Second re-review (Codex, 2026-11-27): READY_WITH_CORRECTIONS**, on 61fca2c. R1, N1, N2, N3 and F1
were resolved, F7 resolved for the earlier scenarios, F5 partly, and F6 deferred as agreed. Its
corrections, applied:
- N4: an overview of an unheld game left a lock behind for the process's life. Now a lock exists
  only for a game the prewarm may be on.
- N5: a game evicted and held again while the worker replayed one of its plies got a second lock,
  and the old run went on, since the key was held again. Now the lock lives on while the worker
  uses it, and the run checks its hold's number.
- Nit: the guard hashed every request it sent even with the bound off. Now only a run with the
  bound on does.

**Tests.** `tests/agent/test_latency.py`:
- a request extending the last one is bounded and not counted;
- a bound of 80k or over is counted, and the count decides;
- a changed earlier message, or other tools, is counted;
- no bound after a request the guard did not check, or in a new moment;
- the bound is on by default, and `CALLIOPE_GUARD_BOUND=0` turns it off;
- no bound without the answer's output tokens, or without a counter;
- a Claude answer missing a usage count, through the real adapter, gives no bound (F1);
- the last request's size is the bound's floor (F1);
- OpenRouter keeps `counted+usage` (F2);
- `largest_counted` leaves out `bounded` lines;
- prewarmed summaries make `game_overview` read no ply, and its whole answer equals a replay's;
- no prewarm by default (no lock either), and nothing analysed without cached plies;
- a game held by `ply` alone is prewarmed once the build exists;
- one worker takes the games in turn, keeps at most 4 queued without their work state, and skips a
  game over 600 plies (F5, N2);
- eviction takes a game out of the queue, its mark and its lock (N2);
- `facts` on an earlier process's game never starts the engine (N1);
- an evicted game's prewarm is dropped (F5);
- an overview of an unheld game leaves no lock (N4);
- a game evicted and held again while its ply is replayed keeps one lock, its old run stops, and
  the new hold's run summarizes it (N5);
- a summary published while `_summary` waited is checked against the files read again (F3);
- a prewarm still reading at `close` returns within the deadline and never uses the engine (F4).

Agent, server and boundary suites: 1,074 passed, the known `test_digest` full-view failure apart.

**Measurement** (at 7681853, with the bound on and before the reviews' fixes, which change no
request or answer). `hung` again with this change (`01M8EERVZWNCSA5ZEC05BBWAVT`, $0.075): 453 s. The guard counted 8 requests, each
conversation's first, and bounded 24 (11 s against 61 s). The prewarm summarized 71 plies in 42 s in the background, and `game_overview` answered in 23 ms (49 s against
11 s of tool time). The two parts together saved 88 s, 14% of the first run. The rest of the 162 s
difference is the model's: 32 turns against 37, so 389 s against 449 s of answers, within one run's
spread. Both runs submitted all three moments, and every guard verdict was `send`.

**Decision (owner, 2026-11-27): merged, the bound on by default.** B4's guarantee for the Claude
API now rests on the bound wherever it is under 80k, and on the count elsewhere. The bound is
measured, not proven (above). `CALLIOPE_GUARD_BOUND=0` restores the count on every request. The
harness tests that script `_Model`'s counts (`test_tb_harness.py`, `test_wg.py`,
`test_rev19_writer.py`) turn the bound off, since their fake usage does not match those counts.

**No score row.** The guard's verdicts are the counted ones wherever the bound is not under the
count, and the prewarm changes no tool's answer, only when a summary is made. One run on each side
measures the waits, and neither run was judged.

## 2026-12-02 — the human commentary corpus: its lines measured, its games a set

**Why.** In five judgings of the eight games, the decisive causes that need a requested line
(`on_request`) were explained in 3 of 14, against 92 of 100 for those in the digest. The question
was whether Calliope should supply such lines. That needed to know which lines human annotators
add. Any change would also need games beside Validation's, which have been measured through
twenty revisions. The owner's corpus of public Lichess studies (`commentary-research/`, 1,867
comments, 119 games without comments) holds both. The finding (`rx-evidence/human-lines-2026-12-02.md`)
is that the two always-missed moments had their lines from `compare_lines`, and that human
alternatives are mostly within the engine's first five. Supplying lines is not taken up. The
corpus set is kept for a measurement on new games.

**What.**
- `tools/rx/corpus.py`:
  - `lines` plays each variation a human attached to a game move from that move's position and
    classes it (an alternative better, worse or similar for the mover than the game's move, and
    ranked among the engine's first five; or a continuation that leaves the game at the mover's or
    the reply's move). It also measures plies, captures, checks, a mate at the end and material.
    It writes no comment text.
  - `select` proposes games: amateur studies by default, since a model may remember a famous game
    and its notes.
  - `import` writes a game's moves under neutral headers to the set's PGN directory, and the
    game's comments to `RX_DATA/corpus/hints/`, outside the repository.
  - `hints` prints each fixed moment with the comments on and beside it, for the reviewer writing
    its key causes. A comment is a lead, never a key cause.
- `tools/rx/manifest.py`: the `corpus` set (`CORPUS`, eight amateur games, at most two a study),
  built as Validation is, moments by `rx_moments` (`CHOSEN_SETS`). It is not a test set.
  `python -m tools.rx` and `tools.rx.batch` accept it.
- `.gitignore`: `commentary-research/`. The corpus is its authors' text and is never committed.

**Tests.** `tests/agent/test_corpus.py`.

**No score row.** No harness, tool or model changes; the set is not judged yet.

## 2026-12-04 — a plain LLM against Calliope on the same 24 moments (branch `rx/baseline`)

**Why.** The midterm review asked for a plain LLM's commentary and Calliope's to be compared on the
same metric. No tool-free arm had ever been scored.

**What.** The finding is in `rx-evidence/baseline-llm-2026-12.md`, and its scripts are in
`rx-evidence/baseline/`. On the 24 moments of `m8-rev20-claude`, `claude-haiku-5-5` wrote two
tool-free arms: B0, the moves only, and B1, the moves with the stored grade, evaluations and best
line. Rev. 20's commentaries were judged with them, blind, under `judge_v2_nocite`. That judge is
judge v2 without citations: the reference and its boards are the only evidence. Results:

| Arm | M1b | M2b | Score |
| --- | ---: | ---: | ---: |
| B0 | 49.1 | 0.17 | 1.75 |
| B1 | 32.7 | 0.26 | 2.62 |
| Calliope rev. 20 | 9.1 | 0.87 | 4.25 |

Rev. 20's own row is M1b 4.57, M2b 0.87, score 4.33. The protocol without evidence counts lines
extended past the reference against Calliope. The API cost was $0.119; the judging ran on the
owner's subscription.

**Tests.** None. These are evidence scripts, not code under `src/` or `tools/rx/`; `validate.py`
checked every judging against its schema and its bundle.

**No score row.** `tools.rx score` makes a row from RX runs and their audited judging exports. It
has no tool-free arm and no judge protocol without citations.

## 2026-12-04 — the web app for a player: one-step start, key moments, importing a game (branch `app/usability`)

**Why.** Using the app took a developer's steps: environment variables and a command line, a PGN
pasted by hand (the midterm review named this), and a result page that opened on move 1 with
English per-move text, an unexplained `·` for AI commentary, and engine settings in plain view. In
the owner's Windows `.venv` the `anthropic` package was missing, so the server silently chose
OpenRouter although a Claude API key was set.

**What.**
- **UX-1, one-step start.** `start-calliope.cmd` (Windows, double-click; it runs
  `tools/serve/start.ps1`) and `start-calliope.sh` start `tools.serve --open` with the repository's
  `.venv` and `.env`. `tools.serve` finds Stockfish without `CALLIOPE_STOCKFISH_PATH`: then
  `stockfish` on PATH, then a Stockfish unpacked under `.venv/stockfish*/` or a root `stockfish*/`
  folder (`find_stockfish`). With `--open`, an app already answering on the port is opened instead
  of a second start failing (`already_running`). A warning is printed when the Claude API key is
  set but the commentary goes to OpenRouter because `anthropic` is missing (`model_notice`).
  `.gitattributes` keeps the scripts' line endings.
- **UX-2, the result page.**
  - A **key moments** panel above the move: blunders, mistakes, the miss / brilliant / great
    labels and every ply with an AI commentary, one button each (`keyMoments`).
  - A game opens on its first AI commentary, else its first key moment (`openingPly`). In server
    mode it moves there when the commentary arrives, until the reader moves.
  - Under each move's title, the move in Korean words ("흑 나이트가 f7의 기물을 잡음", `sanKo`).
    The same words are the move list's tooltips.
  - The move list marks AI commentary with an "AI" badge instead of `·`. Under the grade table
    there is a legend of the symbols and a 「기보 읽는 법」 box (also on the start position).
  - Engine and grading settings are folded under 「분석 정보」. The proposition list is folded.
    Server citation codes show as `s1·score` (`chipLabel`), with the full id as the chip's title.
    "Tier 0 · 자동 메모" is now "자동 메모".
- **UX-3, importing a game.** The analyse panel has 「온라인 대국 불러오기」.
  - A Chess.com username or profile link lists that player's standard games of the last two
    months, newest first (`api.chess.com/pub`); a click starts the analysis.
  - A Lichess game link fetches that game (`lichess.org/game/export/{id}`) and starts it.
  - Both public APIs allow browser requests (CORS). Lichess's per-user listing answered 404 on
    2026-12-04, so Lichess is by game link only.

The per-move explanation is still English (`phrases_en_v1`); a Korean phrasebook is open work.

**Tests.** `tests/tools/test_serve_start.py`; `tests/viewer/test_viewer_ux.py` with `check_ux.js`
(a fake fetch for both sites); `test_viewer_ai.py` updated for the chips' title. In WSL,
`tests/viewer`, `tests/tools/test_serve_start.py`, `tests/server/test_serve_commentary.py` and
`tests/server/test_web.py` pass: 90 passed, 1 skipped.
`test_run_commentary_deadline_sets_abort_and_returns_timeout` fails under the Windows `.venv` on
`main` as well.

**No score row.** No harness, tool, guide or model change: the commentary is the same.

## 2026-12-04 — the AI commentary follows the analysis (branch `app/auto-commentary`)

**Why.** The owner asked that a posted game get its AI commentary without a second click, and that
the result page open before the commentary is written.

**What (UX-4).**
- `POST /api/games` takes `commentary: true` (a trusted Host only, as the commentary route).
  - When the analysis is done, the commentary is queued at once.
  - Otherwise the game waits in `Server.auto_commentary`. `Jobs.on_done`, called after each
    finished analysis (wired by `tools.serve`), queues the commentary then. A game that finishes
    before it is added is caught by a re-check.
  - A game that already has a current commentary is not written again.
  - The answer's `commentary` says what happened: `after_analysis`, `started`, `exists`,
    `unavailable` or `failed`.
- The commentary checks moved into `Server.start_commentary`, shared by the commentary route and
  the follow-up. `GET /api/games` adds `commentary`: whether a generator is available.
- **The page.**
  - The analyse panel has 「분석이 끝나면 AI 해설도 바로 만들기」 (on by default, remembered per
    browser; shown only when a generator is available). The import uses it as well.
  - The progress screen says the commentary will follow.
  - The result page opens when the analysis is done. The commentary arrives ply by ply as before,
    now also in the key moments panel. The page moves to the first commentary until the reader
    moves.

**Parallel.** The commentary cannot run alongside the analysis of the same game: its moments are
chosen from the finished grades, and its tools read the stored analysis. Inside a run the tier-2
moments are sequential: each new conversation carries the earlier moments' summary (rev. 9).
Running the moments or tier 1 in parallel would change the measured harness and need its own
score row. Different games already queue behind one commentary worker.

**Tests.** `tests/server/test_auto_commentary.py`. In WSL, `tests/server`, `tests/viewer`,
`tests/tools/test_serve_start.py` and `tests/test_package_boundaries.py` pass: 231 passed,
1 skipped. No real commentary run was made for this change (it would spend about $0.1).

**No score row.** The harness is unchanged.

## 2026-12-04 — the web app after a review of its real screens (branch `app/auto-commentary`)

**Why.** An Antigravity worker used the app in a real browser: desktop 1280 px and phone 390 px,
light and dark, three games. It reported 17 findings: 8 bugs, 7 clear improvements and 2 owner
decisions. Its report and 27 screenshots are outside the repository
(`%TEMP%/agy-ui-review/report.md`). Each claim was checked against the code before it was fixed.

**Fixed (UX-5).**
- **Phone.** No horizontal overflow at 390 px: the grid track is `minmax(0, 1fr)` and the panels
  are `min-width: 0`. The white player's bar comes right under the board. A pinned preview
  scrolls the board into view, and the preview bar sticks to the top.
- **Desktop.** The preview bar lies over the black player's bar, so the board no longer moves
  57 px.
- **Citation chips.** Hovering a chip highlights its proposition again. `previewOn` adds
  listeners and no longer replaces the chip's `onmouseenter`. Chips wrap (inline blocks), and the
  proposition list shows short ids as the chips do.
- **AI panel.** The note on what was checked appears only above a commentary. 「AI 해설 다시 생성」
  is a plain button and asks before spending again.
- **Navigation.**
  - Opening a game from the list is a history step, so 뒤로 가기 returns to the list.
  - Ctrl / Alt / Meta shortcuts (Ctrl+F, Alt+←) are left to the browser.
  - The opening move is scrolled into view in the move list.
  - A click on the evaluation graph is measured on the drawing.
- **Readability.**
  - The evaluation bar is 28 px, and a two-digit evaluation shows one decimal (`10.0`).
  - The black player's dot has a visible border in dark mode, and the 부정확 / 우수 badges use dark
    text.
  - The underline hint appears only where something is underlined.
  - A move written with its origin reads with it ("백 a파일 룩이 c1로 이동").
- **Analyse panel.**
  - The paid 「AI 해설도 바로 만들기」 sits above the import, so it stays in view when a list
    opens.
  - The range box is wider, and its hint names it.
  - The home page hides 「새 분석」, and the link is no longer underlined.
  - The progress screen names the move as `3.Bb5` and says the analysis goes on after leaving.
  - The server's input errors are shown in Korean (`koError`).

**Not done.**
- Korean names for the claim templates (`better_alternative_v1`) and before/after labels on
  propositions: these belong to the Korean phrasebook.
- Signed numbers in the evaluation bar, and the graph's round marks and hover readout.
- SVG pieces instead of font glyphs.
- The two owner decisions: whether a game opens at its first key moment or at the start, and the
  header's buttons and title.

**Tests.** `test_viewer_ux.py` adds the move's origin and the Korean errors. `test_viewer.py`'s
progress line is now `3.Bb5`. In WSL, `tests/viewer`, `tests/server`,
`tests/tools/test_serve_start.py` and `tests/test_package_boundaries.py` pass: 233 passed,
1 skipped. The phone layout was checked at 390 px in an iframe, and the desktop in Chrome.

**No score row.** The commentary is unchanged.

**The two decisions (owner, 2026-12-04).**
- **The opening ply.** A game opens at the start position (`openingPly`). A partial analysis opens
  at its first analysed ply, and nothing moves the board on its own any more. The start panel has
  「첫 핵심 장면 보기」, and the first key moment's button is outlined. A key moment shows its
  grade, 부정확 included. A ply with only a tier-0 note is marked 메모, not AI.
- **The header.** The title is 「Calliope」, a link home (no link on a `file://` page). In the web
  app, 「결과 파일 열기」 leaves the header and becomes a small link under 「지난 분석」. The static
  viewer keeps it in the header.

In WSL, `tests/viewer`, `tests/server`, `tests/tools/test_serve_start.py` and
`tests/test_package_boundaries.py` pass: 233 passed, 1 skipped.

## 2026-12-04 — one screen on a computer: board, commentary, move list (branch `app/desktop-layout`)

**Why.** At 1440×900 the result page needed scrolling: the move list, the grade table and the
settings sat under a long AI commentary. The owner chose a layout that fits one screen, with the
engine's commentary and the AI commentary in one card.

**What (UX-6).**
- **Layout (861 px and wider).** The page is one screen, with no page scroll.
  - At 1280 px and wider there are three columns: the board column (board, players, controls,
    a thin graph), the commentary column (key moments, then one card that scrolls) and the move
    list (250 px, scrolling on its own).
  - From 861 to 1279 px the move list sits under the commentary.
  - The board follows the height: `min(720px, 100vh − 320px)`.
  - The phone layout is unchanged.
- **One card.** Its head is the engine's verdict: the move, the grade badge, the move in words and
  played / best. Then comes a Korean sentence from the grade and label (`plyKo`). The English
  explanation is folded under 「엔진 설명 (영어)」. The AI commentary follows, with its 「해석」
  marks, so facts and reading stay apart.
- **Removed or moved.**
  - The grade-count table is gone: each player's bar shows ?? / ? / ?! (`errorCounts`).
  - Its legend and the notation guide moved to 「?」 in the header, a popover.
  - The rule-based 「근거 주장」 list (template names) is gone.
  - The AI note is only the 「출처 확인」 badge's tooltip and in 「?」.
  - Citation chips and the proposition list hide behind 「근거 보기」. A sentence still previews
    on the board what it cites (hover; a click pins it).
  - The settings are a small fold under the move list.
  - The underline hint is the underlines' tooltip.
- **Graph.** Round marks are HTML over the stretched drawing, with 「백 우세 ↑ / 흑 우세 ↓」 and a
  move and evaluation readout on hover.
- **`?ply=N`** opens a game at a move.

**Not done.** A Korean phrasebook for the per-move explanation, and SVG pieces.

**Tests.** `test_viewer_ux.py` adds `plyKo` and `errorCounts`. In WSL, `tests/viewer`,
`tests/server`, `tests/tools/test_serve_start.py` and `tests/test_package_boundaries.py` pass:
234 passed, 1 skipped. Checked in Chrome at 1920×1080, 1440×900 and 1100×800, and at 390 px.

**No score row.** The commentary is unchanged.

**After the Claude review (same branch).** A Claude worker tested 13 viewports in light and dark
against the previous viewer. It found 6 bugs, 6 clear improvements and 3 owner decisions (report:
`%TEMP%/claude-qa/REPORT.md`). Fixed:
- **Board size.** The board is bounded by the width as well, so the commentary column keeps at
  least 360 px: it had shrunk to 140 px at 900×1000.
- **Height budget.** It is 342 px, so the graph's bottom is no longer cut.
- **Key moments.** They are no longer cut to two rows, which had hidden 26.Kd2 ??.
- **Graph.** The side labels sit on a chip and both read. The hover readout is an HTML box with a
  pointer line instead of the slow native tooltip.
- **Phone.** The players' error counts take their own line again; the bar had broken.
- **`?ply`.** An out-of-range value is clamped to the game.
- **Repeated text.** The Korean verdict says only a label's meaning; the badge already names the
  grade.
- **Start position.** Its hint describes sentence hover and pin, and a previewing sentence has a
  tooltip.
- **English fold.** It keeps its state across moves.
- **「?」.** It closes on Esc, sits under the phone's header, and lists 「… 판정 보류」 again.
- **「근거 보기」.** It appears only on a move with an AI commentary.
- **Two columns.** The move list is `minmax(190px, 30%)` tall.
`tests/viewer` passes: 36 passed.

**The review's three decisions (owner, 2026-12-04).**
- **The AI's verdict sentence is dimmed.** The first sentence that cites the engine's judgement
  repeats the card's head. It shows smaller and muted (`.sent.echo`), with a tooltip saying so. The
  commentary itself is unchanged.
- **The players' bars list the labels that occurred.** After ?? / ? / ?! they show the labels
  that occurred (!! ! ✗ □) and the undecided (…), each only when it is above 0 (`errorCounts`).
- **A sentence previews all it cites.** Hovering a sentence shows the frames of every proposition
  it cites, one after another; once pinned, ◀ ▶ steps through them.
`tests/viewer`, `tests/server`, `tests/tools/test_serve_start.py` and
`tests/test_package_boundaries.py` pass: 234 passed, 1 skipped.

## 2026-12-04 — Black's mate as the digest writes it, `-M3` (branch `agent/signed-mate`)

**Why.** An outside agent (Antigravity CLI, Gemini 4 Hydrogen low and medium) ran RX's task through
the MCP server alone on 16 games of train, validation and corpus, two efforts, 32 runs. It wrote
Black's mate as the digest serves it (`score_text`: `M3` White mates, `-M3` Black mates). S3 refused
it 18 times as "'-M3' is neither a move, a score, a mate, a square nor a cited number": the mate
pattern had no sign. Haiku 5.5 (arm A) and GPT-6 Luna hit the same refusal in RX's runs. The agents
read the refusal as a notation rule ("Korean notation requires mate terminology") and deleted the
mate.

**What.**
- S3's mate token is `[+-]?(M|#)n`. With a sign it names the side that mates, as a score's sign does,
  and must be the cited mate: `-M3` is Black's mate in 3. Without a sign it is either side's, as
  before (`sentences.check_token`).
- `Allowed.mates` keeps a cited `engine_score`'s mate in White's view (`mate_white`), not its absolute
  value (`propositions._engine_score`).
- `token_rule.mate` in `agent_definitions_v1` says so.
- Not changed: the guidance digest (`agent_guidance_v15`; the rule's statement is not in it) and the
  build id (engine, profile, reasoning), so RX's bases stay valid.

**Tests.** `test_commentary.py`: the token rule's table (`+M3`, `-M3`, `-#3` against White's mate),
Black's mate written with and without a sign, in a sentence. `test_propositions.py`: an
`engine_score` whose mate is Black's allows `-M1` and `M1`, not `+M1`.
In WSL, `tests/agent`, `tests/tools`, `tests/test_package_boundaries.py` and
`tests/test_definitions.py` pass: 962 passed, 70 skipped. Left out: the digest golden
(`test_the_full_view_is_todays_answer_field_for_field`) and `test_calibrate_curve.py`, which fail on
`main` in this environment too (the Linux engine build, `zstd` missing).

**Score row.** Pending: `python -m tools.rx score run` needs the owner's approval for its API cost.

## 2026-12-04 — a number on a Korean counter: the refusal says how to write it (branch `agent/signed-mate`)

**Why.** In the agy diagnosis (the entry above), `1순위`, `7랭크` and `3수` were S3 number
violations 33 times out of 41; Haiku 5.5 (arm A) had `1` refused 157 times or more. The refusal
named the digit only, and the agents found "최선수" by trial, a round trip each.

**What.** The rule is unchanged. A number violation whose token stands on a Korean counter word
(`순위`, `랭크`, `번째`, `위`, `수`, `줄`) carries `hint` (`sentences.COUNTED_HINT`, Korean): such a
number is checked as a number; without a cited source, write it without digits (1순위 → 최선수,
7랭크 → 일곱째 줄, 2번째 후보 → 두 번째 후보), and a mate's count as a cited mate (`M3`).

**Tests.** `test_commentary.py`: the four counter forms carry the hint, a bare number does not, a
cited number on a counter passes.

## 2026-12-04 — the guide `commentary_ko_v9`: citing per sentence, cite before deleting, the opening (branch `agent/signed-mate`)

**Why.** The agy diagnosis (the entries above) showed three things the guide did not say.
- Citing is checked per sentence. Most move and square refusals were values the agent had read,
  including the commented move itself, written in a sentence that did not cite their source.
- Refused values were deleted instead of cited: 45 of 93 (low) and 29 of 82 (medium) refused tokens
  were gone from the next submission. Every commentary ended `SOURCE_VERIFIED`, with less in it.
- v8 asks for the opening in the first scene. `game_overview`'s moves have no handle, so `1.e4`,
  `2...d6` and `6.Bd3` were refused.

**What.**
- `commentary_ko_v9` is v8 with three additions in 「제출」:
  - citing is checked per sentence, and a sentence that writes the commented or best move cites the
    judgement (j);
  - on a refusal, add the value's source to that sentence's `cites` first, and remove the value only
    when no source has it;
  - the opening and earlier scenes are written with move notation only where the sentence cites the
    move, otherwise in words; `game_overview`'s moves cannot be cited.
- The MCP server (`build_server`, `tools.mcp`) and the web app (`tools/serve/commentary.py`) serve
  v9. RX stays on v8 (`tools/rx/run.py` `guide_of`): its lesson sets name v8 and would need to be
  written and approved again (`tools/rx/lessons.py`).
- `prompt.commentary_ko_v9` is in `agent_definitions_v1`; the build lists v9, v8 and `check_ko_v1`.
  `agent_guidance_v16` pins v15's digest: the instructions, descriptions and searches it covers are
  unchanged.

**Tests.** `test_guidance.py`: v9 is v8 with the additions and no other line changed, the served
guide is v9, RX's arm A keeps v8, `agent_guidance_v16`. `test_server.py`: the build's prompts.

## 2026-12-04 — `submit_commentary`'s input schema carries its arguments' shapes (branch `agent/signed-mate`)

**Why.** `items`, `sentences`, `propositions`, `position` and `agent` were free objects in the input
schema; their shapes were only in the description (about 2 KB). In the agy diagnosis, agy (Gemini)
sent `items: [null, …]` or `agent: [null]` 11 times in 10 of 32 runs. The SDK refused those before
the session saw them, so they are not in `tools.jsonl`. RX's harness already gives Haiku a typed
`submit_commentary` (rev. 20, `_codes_only_tools`).

**What.**
- `submit_commentary`'s schema gives an item (`ply`, `position`, `move`, `propositions`,
  `sentences`; `sentences` required; at most 16), a sentence (`text`, `class` sourced |
  interpretation, `cites` strings, `states`), a proposition (`id`, `kind` one of the kinds, more
  fields allowed), a position (`ply` and `at`, or `from_root`) and `agent` (`name`, `model`)
  (`server.py`, `WithJsonSchema`).
- Only the schema changes. Validation is the free dicts' as before, so a malformed item is still
  the session's refusal of that item, with its message, not an error of the whole call.
- `agent_guidance_v17` pins v16's digest: the digest covers instructions, descriptions and
  searches, not input schemas. `agent_tools_v11` is unchanged: the tools' behaviour and answers are
  the same.
- RX's harness still replaces the schema with its own when it does (`_codes_only_tools`).

**Tests.** `test_server.py`: the schema's shapes, and a submission of a good and a malformed item
answered accepted and refused per item. `test_guidance.py`: `agent_guidance_v17`.
With the three entries above, in WSL: `tests/agent`, `tests/tools`, `tests/server`, `tests/viewer`,
`tests/test_package_boundaries.py`, `tests/test_definitions.py` 1144 passed, 107 skipped;
`tests/reasoning`, `tests/facts`, `tests/results` 1071 passed, 44 skipped. Left out as on `main` in
this environment: the digest golden and `test_calibrate_curve.py`.

## 2026-12-04 — the four changes above, measured (branch `agent/signed-mate`)

**agy, the same 32 runs again** (16 games × Gemini 4 Hydrogen low and medium, MCP only, RX's task
with the fixed moments; before → after, low / medium):

| | before | after |
| --- | --- | --- |
| items refused | 26 % / 24 % | 28 % / 25 % |
| refused tokens deleted on resubmission | 45 of 93 / 29 of 82 | 31 of 90 / 17 of 91 |
| refused tokens kept with more cites | 24 / 24 | 50 / 41 |
| refusals of a signed mate (`-M3`) | 7 / 11 | 0 / 0 |
| refused opening moves (move 8 or earlier) | 5 / 8 | 1 / 0 |
| required moments never accepted | 1 / 1 | 0 / 0 |
| refused items never resubmitted | 3 / 2 | 0 / 0 |
| calls refused by schema validation (`items: [null, …]`, `[true, …]`) | 6 in 5 runs / 5 in 5 | 10 in 4 / 7 in 3 |

- The mate fix and guide v9 did what they were for. Signed mates pass, opening moves are no longer
  written uncited, and refusals are met by citing more than before: deletion fell from 48 % to 34 %
  (low) and from 35 % to 19 % (medium).
- The refusal rate did not fall. The counter hint (`hint`) comes with a refusal, so it cannot prevent
  the first one; number refusals stayed (15 → 13, 26 → 34).
- The typed schema did not help agy. agy calls MCP tools through its own `call_mcp_tool`, whose
  `Arguments` is a free object, and it kept sending `null` and `true` for items and agent. The
  schema stays: it is what a client that binds MCP schemas natively sees, and RX's harness already
  types the same shapes.
- Examples of violations are capped at 40 a run, so the violation counts are lower bounds.

**Score row** `agy-fixes-claude`. `python -m tools.rx score run` on 184800218248 and 185264271324
(harness rev. 20, `claude-haiku-5-5` on the Claude API, $0.138). Judged by judge v2 in two fresh
headless Claude Code sessions on the owner's login (`claude-opus-5-5`, the method of 2026-11-24);
both audits passed on the first judging. Completion 6/6, M1b 9.76, M2b 0.833, score 4.0, 41
sentences (`rev20-codes-claude` on the same two games: M1b 2.27, M2b 0.667, score 4.33, 44
sentences).
- The four wrong sentences are about material and attacks: material compared at the wrong point,
  an attack that already stood written as new, the side of a double attack, a pawn's state placed
  in the wrong line. None writes a mate or a counter word.
- Under the harness the writer gets guide v8 and the harness's own schema, so only the S3 changes
  reach it. The difference is within two games' spread (rev. 20 on 24 moments: M1b 4.57).

## 2026-12-04 — S3: an engine line's rank and a mate's count; `d6+` is a move (branch `agent/s3-counts`)

**Why.** After the counter hint, the agy rerun still had as many number refusals (15 → 13, 26 →
34): the hint comes with a refusal. Most were `1순위`, `2순위` (an engine line's rank) and `3수`
(a mate's count). Both are facts of the cited line, but S3 had no integer for them. Separately, a
bare pawn push with a check mark (`g3+`, `d6+`) was read as a square and refused even when cited;
review 2026-11-11 P4-7 had found it. MCP design §5.3 rule 1 makes only a bare `[a-h][1-8]` a
square.

**What.**
- A cited `engine_score` allows its line's `rank` and, when its score is a mate, the mate's count
  as integers (`propositions._engine_score`). So `엔진의 2순위` and `3수 만에 메이트` pass when that
  line is cited. A judgement (j) alone does not give them: it is cited in nearly every sentence, so
  that would allow a bare `1` anywhere.
- A pawn push with `+` or `#` is a move (`sentences._PAWN_PUSH` is `[a-h][1-8]`). It must be a
  cited move whose mark holds, and an uncited one is refused as a move, not as a square. A bare
  `d6` is still a square (AG7-D §5). The `17. ... Ra3` half of P4-7 stays with P4-4.
- The counter hint says the line (s) or the mate can be cited for these numbers.
- `token_rule.move` and `token_rule.integer` say so.

**Tests.** `test_propositions.py`: a cited line's rank and mate count pass, another number does
not, and a line without a mate gives no count. `test_commentary.py`: `d7+` and `1.d7+` cited pass,
`d7#` (not a mate) and an uncited `e7+` are refused, a bare `e7` is a square.

## 2026-12-04 — RX on guide v9: harness rev. 21 (`harness_guide_v5`) and the plain arms (branch `agent/s3-counts`)

**Why.** Guide v9 helped agy: refused values were cited instead of deleted, and no opening move was
written uncited. It reached neither RX nor the web app, though. RX's plain arms (A, B, D) served
v8. Arm H, which the score runs use and the web app's AI commentary runs on (`tools/serve`, rev.
20), gives its writer `harness_guide_v4`, not the MCP guide. The lesson sets that name v8 are
`lessons_v1` (`NOT_PROMOTED`, it runs only to reproduce its result) and `candidates_v1` (screening
done 2026-11-06). No `APPROVED` or `PROMOTED` set uses the full guide, so none has to be written
and approved again.

**What.**
- **Harness rev. 21** is rev. 20 with `harness_guide_v5`. Every revision table names 21 where it
  names 20: messages, frames v7, tiers, tier-1 guide v5, the lean and short-handle steps,
  completed cites, the writer, standing numbers, codes only.
- `harness_guide_v5` is v4 with guide v9's additions, in code-citation words:
  - citing is checked per sentence, and a sentence writing this or the best move cites `j…`;
  - an engine line's rank and a mate's count are written by citing its `s…`, and a mate is `M3` or
    `-M3`;
  - on a refusal, add the value's code to that sentence's `cites` first, and remove the value only
    when no code has it;
  - the opening and earlier scenes are written in words where no cited source has the move.
- **The plain arms** serve `commentary_ko_v9` (`tools/rx/run.py` `guide_of`). A run with
  `--reproduce` serves v8, the guide `lessons_v1` was written for, so its result can still be
  reproduced. A v8 set used on a new run is refused as before (`lessons.use_problems`).
- `tools/serve` accepts `--harness-revision 21`. The defaults (`score`, `serve`) stay 20 until
  rev. 21's score row.

**Tests.** `test_rev20_codes.py`: rev. 21's info is rev. 20's but the guide, and v5 is v4 with the
additions and three lines changed. `test_guidance.py`: the plain arms' guide, v8 to reproduce.
`test_rx4.py`: the synthetic sets are written for v9, and the reproduced one for v8.

## 2026-12-04 — rev. 21's score row; rev. 21 is the default (branch `agent/s3-counts`)

**Score row** `rev21-guide5-claude`: `python -m tools.rx score run --harness-revision 21` on
184800218248 and 185264271324 (`claude-haiku-5-5` on the Claude API, $0.123). Completion 6/6, M1b
2.17, M2b 0.833, score 4.5, 46 sentences. On the same two games, rev. 20 was M1b 2.27, M2b 0.667,
score 4.33 (`rev20-codes-claude`), and `agy-fixes-claude` was M1b 9.76, M2b 0.833, score 4.0. Its
three wrong sentences are readings, none about a mate, a rank or an uncited move:
- `29...a5` called a side attack;
- the f6 rook called a defender of d8 it never defended;
- the b2 pawn called backward after `14.bxc3` took it to c3.

**Judging.** Judge v2 in fresh headless Claude Code sessions on the owner's login
(`claude-opus-5-5`, the method of 2026-11-24). Part 1 passed its audit on the first judging. Part
2's first two judgings failed theirs and were discarded before any join, their files moved out of
the part:
- the first wrote to its own scratchpad outside the part (`mkdir -p …/scratchpad`, then a file
  there);
- the second wrote `../show.py` in the bundle's directory and ran it.
The third passed. Nothing outside the part was read in either failure.

**Defaults.** `python -m tools.rx score run` and the web app (`tools/serve`,
`DEFAULT_HARNESS_REVISION`) default to rev. 21; `--harness-revision 20` still runs rev. 20.

**Tests.** `tests/server/test_serve_commentary.py`: the default is 21. In WSL with the change above:
`tests/agent`, `tests/tools`, `tests/server`, `tests/viewer` and the boundary and definition tests
pass, and so do `tests/reasoning`, `tests/facts` and `tests/results`. Two timing tests
(`test_game_path.py::test_the_job_budget_holds`, `test_uci_adapter.py::test_no_readyok_and_no_bestmove_after_stop_raise`)
failed while the score run loaded the machine and pass alone. Left out as on `main`: the digest
golden and `test_calibrate_curve.py` (`zstd`).

## 2026-12-05 — Harness rev. 22: the same commentary, sooner (branch `agent/speed`)

**Why.** One game's commentary took 16–17 min in the web app (rev. 21's score row: 1,058 s and
959 s). Tier 2's three moments ran one after another and took three quarters of it. Over the 14
rev. 20/21 score runs, a moment's facts stage (facts, the code check, the judge, its retries) took
130 s on average (51–323 s) and its writer 57 s (25–172 s). Each accepted tier-2 submission was
followed by one more request whose answer was never used (6–13 s). Tier 1 fetched its `ply`
digests one batch at a time after tier 2 (31 s, 34 s and 12 s before its three batches in
`01M907GPBJMW7RMGSD4EH7NBGP`).

**What.** Rev. 22 is rev. 21 with three changes. The tier-1 guide, the frames, the writer and the
checks are rev. 21's.
- **Tier 2's facts at once.** The moments gather and check their facts concurrently, at most three
  at a time (`CONCURRENT_MOMENTS`). Each has its own gate (`Gate.fork`: the moment's state its own,
  the game's accepted commentary, cites and `ply` sources shared), its own guard and its own list.
  The facts stage is told no story, because the other moments are still running.
- **The writers in order.** A moment's writer starts once the moment before it has ended, so the
  writers run one at a time in the moments' order and each is told the moments accepted before it
  (TB-D B1's story). Replaying the 14 runs' stage times, tier 2 would take 341 s on average instead
  of 568 s; running the writers at once too would take 245 s but lose the story between adjacent
  moments (57/58, 30/31/32, 138/139/140 in this corpus).
- **No closing answer.** A tier-2 writer ends once its submission is accepted
  (`Gate.done_early`), as a tier-1 batch has since rev. 13. A refused or held submission still gets
  its answer.
- **Tier 1's digests ahead.** Once every moment has passed its facts stage, the overview and the
  tier-1 plies' `ply` digests are fetched while the writers run (`tier1_ahead`); tier 1 uses them
  instead of fetching them before each batch. Waiting until then keeps a cold `game_overview`
  (48 s on an idle machine, 208 s in `01M907GPBKZCD1T0MKZK45GJ72`) off the facts stages: the server
  answers one call at a time.

**The record.** The run checker pairs the tool calls the agent's record asks for with the server's
`call` lines in order (`check.asked_calls`). Concurrent moments would interleave them, so a turn
holds the run's lock from its `response` line to its last tool answer, and a harness call from its
line to its answer (`tools/rx/turns.py`; re-entrant within a task). The server runs one call at a
time anyway (AG-D C9). Revisions before 22 have no lock and run as before. The web app's progress
counts the moments under way (`tier2.running`) and shows the writer's ply.

**Bounds.** The run's turn, token and cost bounds are checked against the shared totals before
each request, so concurrent moments can pass a bound by the requests already in flight (at most
two).

**Tests.** `test_rev22_speed.py`: with a slow fake model, the facts stages overlap; the writers run
3, 4, 6 in order, the first told no story and the next told the earlier moments; each moment makes
one facts and one writer request; tier 1's digest is fetched before `tiers_plan` and once; the
record pairs with the server's calls. Rev. 21 on the same fakes stays serial with its closing
answer. The turn lock is re-entrant and orders a call made outside a turn after it. The progress
follows concurrent moments and the writer. `test_tb_score.py` expected the score command's default
revision 20 since rev. 21 became the default; it now expects 21.

## 2026-12-05 — A spare request child (branch `agent/speed`)

**Why.** Every Claude API call, `create` and the free `count_tokens` alike, ran in a new
`python -m tools.rx.request` process that imported the SDK first: 1.2–2.2 s a call in WSL, about
65 calls a game.

**What.** The launcher in `tools/rx/model.py` keeps one spare child started, its SDK already
imported (`tools/rx/request.py` imports it before reading stdin). A call takes the spare and starts
the next one. One request still runs in one process: the deadline and the cancel event still kill
it. The launcher compares the environment at checkout, so a key read later from `--env-file` reaches
the next call. Normal exit kills the spare. OpenRouter calls use the same launcher. Calls running
at once (rev. 22) each take their own child; one that finds no spare starts one as before.

**Evidence.** Ten fake calls in WSL with the real SDK import: 12.84 s before and 7.08 s after
back to back; 12.73 s and 3.21 s with 2.5 s between calls (calls 2–10: 1.26 s to 0.21 s each).

**Tests.** `test_rx_model.py`: the preload, reuse, refill, simultaneous checkouts, a late key, both
deadline paths, cancel and exit, with a fake SDK in real child processes. `test_record.py`: the
killed OpenRouter request process is the checked-out child. Done by an Orca worker (Codex) on
`malpleneko/speed-a2-child`, merged into this branch.

## 2026-12-05 — The guard reuses a count and bounds a fresh request (branch `agent/speed`)

**Why.** A count costs a child process and an API round trip (median about 8 s in rev. 21's runs).
A tier-1 batch counted its first request to decide its split, then the guard counted the same
request again. The append bound needs an earlier checked answer, so the first request of each facts
stage, writer and batch was always counted.

**What.** In `tools/rx/guard.py`:
- a native Claude count made by `size` is handed to the next `check` of the same request (the same
  model, messages, tools and effective tool choice);
- when the append bound is not available, the bound is the request's UTF-8 JSON bytes (messages and
  tools) plus 50 tokens a message and a 1,000-token margin, on the premise that a Claude token
  covers at least one byte. Under 80k the request is sent as `bounded` (`parts.bytes_bound`);
  otherwise it is counted. The tier-1 split still counts. `CALLIOPE_GUARD_BOUND=0` turns both bounds
  off; OpenRouter keeps its count plus usage or estimate. The owner approved the fresh bound on
  2026-12-05 (TB-D B4's 100k guarantee rests on it as on the append bound: measured, not proven).

**Evidence.** Replayed on 1,975 of the 1,976 counted requests in 54 Haiku 5.5 score runs (message
lists rebuilt from the records, the tool schemas of their commits): 1.98 / 2.42 / 3.48 bytes per
counted token (min / median / max), the bound never under the count, its smallest gap 12,638
tokens. The one left out stopped at `moment_budget` without a logged request. The four rev. 20/21
runs would make 7–8 fewer counts a game.

**Tests.** `test_latency.py`: the opt-out, the reuse and tool-choice equivalence, changed messages
and tools, the fresh bound, the 80k threshold, the append bound and its floor, missing usage, a new
moment, the OpenRouter path. Done by an Orca worker (Codex) on `malpleneko/speed-a3-guard`, merged
into this branch.

## 2026-12-05 — A ply's summary kept beside the ply cache; the web app writes a game's ahead (branch `agent/speed`)

**Why.** Every commentary job in the web app starts a new MCP process, and its first
`game_overview` of the whole game (to choose the moments) replayed every ply from the ply cache to
make the ply's summary: 48–55 s for the 86 plies of 185264271324 on an idle machine, 207.9 s in an
RX run under load (`01M907GPBKZCD1T0MKZK45GJ72`). The wait came before any model call.

**What.**
- A ply's summary (`_ply_summary`) is kept as `<key>.summary` beside its pair
  (`PlyCache.summary_path`, `stored_summary`, `store_summary`, written with `atomic_write`). The
  replay, the analysis job and `ply` write it; `_summary` reads it after the summaries kept in
  memory and before any replay, and again under the game's lock. A file is read only when its stamp
  (`ply_summary_v1` and the sha256 of the source that makes a summary: `facts`, `reasoning`,
  `results`, `server` and agent's `session`, `digest`, `remarks`), its key, the pair's current file
  digests, its ply and its move all match. The cache key names the reasoning build, not the code
  that renders a ply's record, hence the source digest. A damaged or mismatched file is replayed
  and written again; a cache that cannot be written is logged once.
- `calliope.server` cannot make an agent summary (the package boundary), so the web app's analysis
  job does not write them. `tools/serve` does: when a game's analysis ends, it opens the game in a
  `tools.mcp` process and asks its whole overview once in the background (`warm_overview`,
  `CommentaryJobs.warm`), unless a commentary of the game is already queued or running. A
  commentary job of the game started meanwhile waits for it (at most 300 s) rather than replay the
  game a second time. A failed warm-up is logged and the job replays as before.
- An RX run copies its sealed base, which holds no summaries, so RX still makes them in each run;
  rev. 22 asks the overview only after the facts stages (above).

**Evidence.** A fresh `python -m tools.mcp` over a copy of the validation base, `open_game` then
two whole-game `game_overview` calls: before, 55.1 s then 0.03 s; with this change, the first
process 53.7 s (it writes 86 files), the next process 0.30 s. The answers from the replay and from
the files are byte-identical (8,652 bytes).

**Tests.** `test_latency.py`: a fresh process's overview read from the files with no replay and
byte-identical to a replay; `rx_moments` and `show_game` the same either way; a damaged file, another
stamp, other files and another ply's summary each ignored, replayed and rewritten; a changed source
reads no file; the prewarm reads the files; an unwritable cache answers the same. `test_cache_cost.py`:
the side file's round trip and its mismatches. `test_serve_commentary.py`: a game is warmed after its
analysis and its job waits for it; one warm-up a game; none when its commentary is queued; a failed
warm-up lets the job run; none when commentary is off. The summaries were done by an Orca worker
(Claude) on `malpleneko/speed-a1-summaries`, merged into this branch; the web app's warm-up here.

## 2026-12-05 — The speed changes, measured; rev. 22 is the default (branch `agent/speed`)

**Score rows.** Rev. 22 (this branch, with the spare child, the guard's bounds and the kept
summaries) ran four times on 184800218248 and 185264271324 (`rev22-speed-claude`, `-2`, `-3`,
`-4`). Rev. 21 on `main` (89808ec, a detached worktree) ran three times beside them as the control
(`rev21-control-speed`, `-2`, `-3`). The first runs went one after the other; the later pairs ran
at the same time, a rev. 22 and a control together. All 14 judgings (judge v2, fresh headless Claude
Code sessions on the owner's login) passed their audits at the first judging.

| | seconds a game (each run) | mean | cost a run | M1b | M1s | M2b | score |
|---|---|---|---|---|---|---|---|
| rev. 22 | 343/296, 322/284, 358/296, 334/291 | 316 | $0.11–0.14 | 13.04, 6.38, 8.70, 10.64 | 0, 0, 2.17, 0 | 0.667 ×4 | 3.83, 4.17, 4.0, 4.0 |
| rev. 21 control | 606/619, 514/470, 700/649 | 593 | $0.10–0.15 | 4.35, 9.30, 6.67 | 2.17, 0, 0 | 0.667 ×3 | 4.17, 4.0, 4.33 |

- **Time.** A game takes about 1.9 times less (316 s against 593 s). Rev. 21's own row of
  2026-12-04 took 1,061 s and 962 s; the API was slower that day. Tier 2 took 96–210 s a moment
  with three at once; the last moment ended at 155–214 s instead of 462–518 s.
- **Cost.** The same: rev. 22's requests are rev. 21's less the closing answer.
- **Quality.** Tier 2's wrong sentences pooled: rev. 22 18 of 186 (9.7 per 100), the control 9 of
  134 (6.7); with rev. 21's row of 2026-12-04, rev. 21 10 of 180 (5.6). Fisher's exact test: p = 0.42
  against the control, 0.17 against all of rev. 21. M2b was 0.667 in all seven runs. The wrong
  sentences are the usual kinds (`cause_not_in_lines`, `source`, `piece_or_side`,
  `old_attack_as_new`); none repeats another moment or mixes two moments up, which concurrent
  moments could have caused. The difference is within the runs' spread (rev. 20 ran 2.27 and 9.76
  on these games), but it leans towards rev. 22. The only change to what the agent is told is that
  the facts stage no longer gets the story.
- **The record.** Every run's record pairs with the server's calls (`check.check`: whole), and
  each completed 6/6 moments and every tier-1 ply.
- **The guard.** Rev. 22's runs counted 5–11 requests a game against the control's 13–17. The
  counts left are tier 1's split decisions, requests whose append bound passed 80k after a long
  tool answer, and the first request after a judge's retry.

**The web app, end to end.** `tools/serve --harness-revision 22` on an empty data directory, the
107-ply 184800218248 pasted, then 「AI 해설 생성」 as soon as its analysis ended: analysis 54 s;
commentary 427 s, of which 80 s waiting for the game's summaries (written in 73.7 s after the
analysis), tier 2 203 s with three moments at once, tier 1 144 s for 21 plies; $0.093, 23 plies
accepted. About 8 minutes in all, against 16–17 minutes for the commentary alone before. A game
whose commentary is asked later finds its summaries written.

**Defaults.** `python -m tools.rx score run` and the web app (`DEFAULT_HARNESS_REVISION`) default
to rev. 22; `--harness-revision 21` still runs rev. 21. The API spent on this work: about $1.0.

**Tests.** `test_serve_commentary.py` and `test_tb_score.py`: the default is 22.
`test_survey_rules.py` read the score command's default as the text `default=20` and failed since
rev. 21 became the default; it now reads the number and asks for 18 or later. In WSL:
`tests/agent`, `tests/tools`, `tests/server`, `tests/viewer` and the boundary and definition
tests pass (1,183, with the fix above), and so do `tests/reasoning`, `tests/facts` and
`tests/results` (1,071). Left out as on `main`: the digest golden and `test_calibrate_curve.py`
(`zstd`).

## 2026-12-05 — The analysis job writes each ply's summary (branch `agent/speed2`)

**Why.** In the end-to-end run above, the first commentary job waited 80 s for the game's summaries:
the background warm-up opened the game in a new `tools.mcp` process and replayed all 107 plies from
the ply cache (73.7 s), while the analysis job had held every ply's pair in memory moments before.
Two outside surveys (agy, Codex; 2026-12-05) both ranked this first.

**What.**
- `analyse_game` takes `on_loaded`, called with `(parsed, ply, key, loaded, identity, profile)` once
  a ply's pair is read or written; what it raises is logged and the analysis goes on. `Jobs.on_loaded`
  passes it. `calliope.server` still imports nothing of `calliope.agent`.
- `calliope.agent.session.write_ply_summary` makes the ply's summary from the pair in memory as a
  replay does (`ply_record`, `_ply_summary`; `Session._record` now calls `ply_record`) and persists it
  beside the pair unless the file already holds it (A1's stamp and digests).
- `tools/serve` sets `jobs.on_loaded = summary_writer(jobs.cache)` when AI commentary is on. A write
  that fails is logged once. The background warm-up (`warm_overview`, `CommentaryJobs.warm`) is
  removed: the summaries are on disk when the analysis ends, cached plies included.

**Tests.** `test_serve_commentary.py`: an analysis job with the writer leaves one summary a ply; a
fresh agent session's overview then reads them with no replay, byte for byte the overview a replay
gives; a writer that raises never fails the analysis. The warm-up's tests are removed with it.

## 2026-12-05 — Harness rev. 23: `harness_guide_v6`, and no `game_overview` in tier 2 (branch `agent/speed2`)

**Why.** In rev. 22's eight runs, 4 of the 14 `facts` calls failed with "no fact family": the model
asked for `exposed` (3) and `pawn` (1). `harness_guide_v5` listed the kinds of `facts`' citable items
(`status`, `exposed`, `pawn`, `file`, `pattern`) where the call takes family names. The MCP guide
(`commentary_ko_v9`) already names the families. One tier-2 moment called `game_overview` itself
(plies 41–50) and waited 69.7 s for the game's summaries.

**What.** Rev. 23 is rev. 22 with:
- `harness_guide_v6`: v5 with its `facts` line naming the families (`status`, `pieces`,
  `exchange` for exposure, `pawns` for pawns and files, `patterns`; the default `status`, `material`,
  `pieces`), and saying that `exposed`, `pawn`, `file` and `pattern` are kinds of items, not
  families;
- tier 2 is not offered `game_overview` (`NO_OVERVIEW`); tier 1 never was, and the harness's own
  overview for tier 1 is unchanged.

**Tests.** `test_rev22_speed.py`: rev. 23's tables are rev. 22's but the guide; v6 differs from v5 in
its title and the `facts` line, which names the families; on the same fakes, rev. 22 offers
`game_overview` to tier 2 and rev. 23 does not.

## 2026-12-05 — Rev. 23 and the analysis job's summaries, measured; rev. 23 is the default (branch `agent/speed2`)

**Score rows.** Rev. 23 ran twice (`rev23-guide6-claude-1`, `-2`), each at the same time as a rev. 22
control on the same commit (`rev22-control-guide6-1`, `-2`). Another worker's analysis benchmarks ran
on the machine throughout, so the seconds are slower than the morning's. All judgings passed their
audits. The control's second judging failed `finish` once (part 2: an item's key causes were not
judged one each, and the part held a `check_boards.py` the judge wrote); its files were moved out of
the part and part 2 was judged again in a fresh session, which passed.

| | seconds a game | cost a run | M1b | M2b | score | tier-2 wrong (judged not ok) |
|---|---|---|---|---|---|---|
| rev. 23 | 389/329, 343/341 | $0.111–0.117 | 6.52, 6.98 | 0.5, 0.833 | 3.83, 4.17 | 6 of 89 (6.7 per 100) |
| rev. 22 control | 476/431, 592/450 | $0.124–0.131 | 8.33, 6.38 | 0.833, 0.833 | 4.0, 4.33 | 7 of 95 (7.4 per 100) |

- **What it fixed.** Rev. 23's four runs made 3 `facts` calls and no family error; the controls made
  3 with one (`exposed`), and the model called `game_overview` itself three times. Rev. 23 offers it
  no overview.
- **Quality.** Within the runs' spread: the wrong sentences are fewer, M2b once lower (3 of 6
  moments explained in `-1`). Rev. 22's six runs today pooled M2b 0.72, rev. 23's two 0.667.
- **Time.** Rev. 23 was faster than its control in both pairs (by 87–249 s a game) under the same
  load; the controls' own overview calls, waiting for summaries while the machine was busy, are the
  likely cause. Not claimed beyond these four runs.

**The web app, end to end** (rev. 23, the same empty-directory run as before, the analysis worker's
benchmarks running): analysis 80 s (54 s on the idle machine before; the writer's own cost is below);
the commentary job waited **8 s** before tier 2 started, against 80 s with the background warm-up;
commentary 357 s in all, $0.10, 24 plies accepted.

**The writer's cost.** Writing the 107 summaries from pairs already in memory took 2.33 s in all
(21.7 ms a ply; `write_ply_summary` timed alone after loading every pair).

**Defaults.** `python -m tools.rx score run` and the web app default to rev. 23.

**Tests.** `test_serve_commentary.py` and `test_tb_score.py`: the default is 23. In WSL, the branch's
whole suite: `tests/agent`, `tests/tools`, `tests/server`, `tests/viewer` and the boundary and
definition tests 1,184 passed; `tests/reasoning`, `tests/facts` and `tests/results` 1,071 passed. Left
out as on `main`: the digest golden and `test_calibrate_curve.py` (`zstd`).

## 2026-12-05 — The score command runs on the Claude API by default (branch `agent/score-claude`)

**Commit:** see the branch (the change; no new score row).

- `python -m tools.rx score run` now defaults to `--model claude-haiku-5-5`, the Claude API's Haiku 5.5
  (`tools/rx/score.py`, `MODEL`). Before, it took `tools.rx.model.DEFAULT_MODEL`, OpenRouter's
  `anthropic/claude-haiku-5.5`.
- Why: the owner (2026-12-05) moved score runs to the Claude API. Every score row since rev. 21 was
  already made with `--model claude-haiku-5-5` passed by hand, and the web app takes the Claude API
  first when `ANTHROPIC_API_KEY` is set. The default now says what is run.
- `tools.rx run` and `DEFAULT_MODEL` keep OpenRouter's name: the frozen sets record it and
  `freeze.check` compares a run's model with theirs.
- Tests: `tests/agent/test_tb_score.py` (the pending run's variant names `claude-haiku-5-5`; the parser's
  default goes to the Claude API while `DEFAULT_MODEL` stays OpenRouter's).
- Score row: none new. The rows `rev23-guide6-claude-1` and `rev23-guide6-claude-2` were made with this
  exact configuration (rev. 23, `claude-haiku-5-5`), so the new default reproduces them.

## 2026-12-05 — The web app's product look (branch `agent/ui`)

**Why.** The owner wants the app to look like a finished product for the semester's demo
(2026-12-05): a premium dark look, a full redesign of the home, progress and result screens, and
fonts kept in the repository so an offline demo looks the same.

**What (UI-1).**
- **Look.** Dark by default, gold as the one accent, a light set behind the header's sun / moon
  button (the old 「테마: 자동」 cycle is gone; a stored `light` is kept). Design tokens on `:root`;
  panels with soft gradients and shadows; grades and labels as tinted pills.
- **Type.** Pretendard Variable (subset to Latin and KS X 1001 Hangul, 465 KB), Cormorant Garamond
  600 for the wordmark and move titles, Noto Serif KR SemiBold subset to the headline's glyphs
  (7 KB). All OFL; files and licences in `viewer/fonts/`. `word-break: keep-all` for Korean.
- **Pieces.** The "celtic" set (Maurizio Monge, MIT) instead of Unicode glyphs, inlined once as
  symbols; `boardSvg` draws `<use href="#pc-wK">`.
- **Screens.**
  - Header: monogram, wordmark and tagline; icon buttons.
  - Home: a hero line, the start card (Chess.com / Lichess import first, then PGN), the AI toggle
    as a switch, three feature cards, the earlier games with a state dot.
  - Progress: a centred card with a gold bar.
  - Result: players with a king avatar and error pills; segmented icon controls; an evaluation
    graph with a head line; key moments as compact chips with a gold dot for AI commentary; the
    move's title in serif with the played / best evaluation as chips; the AI commentary as a card
    with numbered sentences; the move list with a gold current move and dots for AI / memo.
  - Phone: the same one column; the header keeps icon buttons only (checked at a true 390 px
    width).
- **Server.** `tools.serve` serves `GET /fonts/<name>.woff2` from `viewer/fonts/` only
  (`calliope.server.web.FONT`); every other path stays 404.
- A styled `.button` no longer shows when `hidden` (`[hidden] { display: none !important; }`): the
  home page showed 「새 분석」.

**Tests.** `tests/server/test_web.py` (the font route; `/fonts/README.md`, `/fonts/../index.html`, a
missing font and a sub-path are 404); `tests/viewer/check.js` counts the sprite's pieces. In WSL,
`tests/viewer`, `tests/server/test_web.py`, `tests/server/test_serve_commentary.py`,
`tests/test_package_boundaries.py`: 105 passed, 1 skipped; `tests/tools` and the app / MCP / serve
tests of `tests/agent`: 43 passed, 1 skipped. Screens checked by headless Chrome at 1440 px (dark
and light) and 390 px.

**No score row.** No harness, tool, guide or model change: the commentary is the same.

## 2026-12-05 — The web app after the design review (branch `agent/ui`)

**Why.** Two reviewers (Codex and Antigravity, as Orca workers, read-only) looked at UI-1 in dark,
light, 1024–1440 px and 390 px. Their reports are in `viewer/local/ui-review/` (not tracked). The
owner asked for their rounds 1 (small fixes) and 2 (structure).

**What (UI-2).**
- **Laptop sizes.** The evaluation graph moved beside the move list, so the board's column is the
  players, the board and the controls (266 px besides the board): the board is as large as the
  height allows and nothing is cut at 1024×768, 1280×720 or 1440×900 (at 1280×720 the board went
  from 320 to 448 px). Between 861 and 1279 px the right column has tabs, 「해설」 and
  「기보 · 평가 흐름」. A narrow board column drops the date from the player bar.
- **AI panel.** Reading first: 「근거 보기」 stays, and 「다시 생성」 and 「해설 새로고침」 go behind 「⋯」
  once there is commentary. The missing-key line shows only while there is nothing to read. At
  the start position and on a move without commentary, a dashed line points to the next one
  (「첫 해설 보기」, 「다음 해설 보기」). The author and time are no longer printed on each card.
  Sentences that preview the board are underlined and focusable (Enter previews).
- **Phone.** A pinned preview floats under the header instead of pushing the board down; closing
  it scrolls back to the sentence that was read. Imported games list as two-line rows.
- **Key moments.** Two rows, then 「전체 N개」; the first moment and the current one look different;
  a legend for the AI dot.
- **Board and bars.** Pieces at 52 of 60 px so the coordinates show; a 5 px corner; the result in
  the text face (「1-0」 no longer reads 「I-O」); zero error pills hidden; the clock in words
  (「10분」); the evaluation bar keeps its sign (+6.2) and has a centre tick.
- **Graph.** An axis column (백 / 흑) instead of labels over the plot, room for the marks at the
  extremes, its own colours in the light theme, the readout kept inside.
- **Contrast.** Light-theme buttons use dark ink on gold (≥ 4.5:1); small gold text uses a darker
  `--accent-text`; placeholders have their own colour.
- **Home.** Tabs 「온라인 대국」 / 「PGN · 파일」, each with its one gold button; a labelled import
  field; 「예시 대국 보기」 under the headline opens the newest finished game; 「지난 분석」 comes
  before the features, with 「결과 파일 열기」 in its head.
- **Progress.** The players as the title, the count large (107 / 107수), the time left beside it,
  the status line small; 「결과 여는 중」 when done.
- **Help.** A close button, a grid legend, scrolls when long; on a phone the long parts start
  folded.
- **Moves.** A sticky head row (# · 백 · 흑).

**Tests.** In WSL, `tests/viewer`, `tests/server/test_web.py`, `tests/server/test_serve_commentary.py`,
`tests/test_package_boundaries.py`, `tests/tools`: 168 passed, 1 skipped; the 2 failures and 2 errors
are `tests/tools/test_calibrate_curve.py`, which fail the same way without this change. The app / MCP /
serve tests of `tests/agent`: 36 passed, 1 skipped. Screens checked by headless Chrome at 1440×900,
1280×720, 1024×768 (dark), 1280×720 and 1440×900 (light) and 390 px (in an iframe).

**No score row.** No harness, tool, guide or model change: the commentary is the same.

## 2026-12-05 — Motion and a real scene on the home page (branch `agent/ui3`)

**Why.** The design review's round 3, which the owner asked for after merging UI-2: what makes a
live demo feel finished — the board and the commentary reacting together, and the product shown on
its first screen.

**What (UI-3).**
- **The home page's scene.** Beside the headline, the example game's first key moment with an AI
  commentary: the board after the move, the move with its grade, the commentary's first sentence,
  「이 장면의 해설 보기」. A click opens the game at that move. It is fetched after the page shows
  (`loadScene`: the result and the commentary listing, 158 KB for the demo game), with a shimmering
  placeholder; any failure removes the card and the headline centres again. On a phone it is a
  compact row (a 108 px board and the sentence).
- **Pieces glide.** One step forward or back slides the moved piece from its square (190 ms, Web
  Animations on the piece's `<use>`; `boardSvg` marks each piece with `data-sq`).
- **Evidence draws in.** Rings scale in and arrows draw from their start (`fx-ring`, `fx-arrow`; the
  arrow is now a `<path pathLength="1">`); the board glows in the preview colour while it shows
  evidence.
- **Entrances.** The result's columns, the home page's sections and the progress card rise in once;
  the progress bar has a moving sheen while the analysis runs.
- Every animation is off under `prefers-reduced-motion: reduce`.

**Tests.** In WSL, `tests/viewer`, `tests/server/test_web.py`, `tests/server/test_serve_commentary.py`,
`tests/test_package_boundaries.py`: 105 passed, 1 skipped; the app / MCP / serve tests of
`tests/agent`: 36 passed, 1 skipped. The home page checked by headless Chrome at 1440×900, 1280×720
and the phone layout; the rings' and arrows' end state checked on a rendered board.

**No score row.** No harness, tool, guide or model change: the commentary is the same.

## 2026-12-05 — Sonnet 5.5 can be picked for a game's commentary (branch `agent/sonnet`, temporary)

**Why.** The owner asked (2026-12-05) to be able to pick Claude Sonnet for the commentary for now,
from the web app as well.

**What (UI-4).**
- **Server.** On the Claude API the generator offers `claude-sonnet-5-5` beside its default
  (`CommentaryConfig.extra_models`; `tools/serve/commentary.py`). OpenRouter offers only its model; a
  server started with `--model claude-sonnet-5-5` offers only Sonnet.
  - A job runs on the model it was started with (`CommentaryJobs.start(model=…)`, the job's
    `model` in its status). A model the server does not offer is refused (400).
  - Sonnet's prices are about 20 times Haiku's in `tools/rx/claude.py`'s table. A rev. 23 game cost
    $0.078 on Haiku (845k input, 82k output tokens; `rev23-guide6-claude-1`), so about $1.5 on
    Sonnet. Its run stops at `SONNET_COST_LIMIT` ($3), not the general $1.
  - `GET /api/games` lists `commentary_models` (id, label, estimate, stop threshold);
    `POST /api/games` takes `commentary_model` with `commentary: true`; the commentary route takes
    `model`.
- **Viewer.** A Haiku / Sonnet switch with each one's estimate under the home page's AI toggle, and
  beside 「AI 해설 생성」 (in 「⋯」 next to 「다시 생성」 once there is commentary). The pick is kept in
  `localStorage`; the default sends no model. The running job's line names its model; each
  commentary card shows the model that wrote it (`modelLabel`).
- The default stays Haiku 5.5. Sonnet is not part of the RX evidence: no score row was made with it.

**Tests.** `tests/server/test_serve_commentary.py` (the offered models, the job's model and stop
threshold, a refused model), `tests/server/test_auto_commentary.py` (the listing, a posted game's
model, the route's model and its 400s), `tests/viewer/test_viewer_models.py` with `check_models.js`
(the requests' bodies, the short names, the card's tag). In WSL, `tests/viewer`, `tests/server`,
`tests/test_package_boundaries.py`: 243 passed, 1 skipped; the app / MCP / serve tests of
`tests/agent`: 36 passed, 1 skipped. No Sonnet run was made.

**No score row.** The default model, harness, tools and guide are unchanged.

## 2026-12-05 — A Sonnet 5.5 game, measured; the web app records the commentary's model (branch `agent/sonnet2`)

**The run.** The owner approved one paid game on Sonnet 5.5 (estimate ~$1.5, stop at $3). The demo
game (107 plies, its analysis cached) was commented through the web app's route with
`{"model": "claude-sonnet-5-5"}` on a copy of its data, harness rev. 23.

| | Haiku 5.5 (2026-12-05 e2e) | Sonnet 5.5 |
|---|---|---|
| commentary time | 357 s | 207 s (72 s of it before tier 2) |
| cost | $0.10 | $0.84 |
| accepted commentaries | 24 | 24 (3 tier 2, 21 tier 1) |
| sentences / characters, the same 24 moments | 78 / 5,541 | 64 / 4,227 |

Sonnet cost about half the estimate (fewer, shorter turns) and wrote shorter commentary that names
whole engine lines and the best move's refutation (6...c6 7.Bxb5 cxb5). The quality was not judged:
no RX run or judging was made, so there is no score row.

**Fixed.** The stored commentaries had `agent: {"name": "commentator"}` only, so the cards' model tag
(UI-4) never showed. The web app's `_TrackingSession` now adds the job's model as `agent.model` to
each `submit_commentary` (an agent that names its own model keeps it; other tools are untouched).
The RX harness is unchanged. Commentaries written before this have no model and show no tag.

**Tests.** `tests/server/test_serve_commentary.py` (`agent.model` on submissions). In WSL,
`tests/server`, `tests/viewer`: 232 passed, 1 skipped.

## 2026-12-05 — The web app in its own window; the model picker beside the AI toggle (branch `agent/app`)

**Why.** The owner asked (2026-12-05) for the web app to open as its own window rather than a
Chrome tab, and for the model choice to sit beside 「분석이 끝나면 AI 해설도 바로 만들기」.

**What (UI-5).**
- **An app window.** `tools.serve --open` now opens Edge or Chrome with `--app=<url>` (no address bar
  or tabs, its own taskbar entry, 1440×900). The browser is `CALLIOPE_APP_BROWSER`, else Edge or
  Chrome where Windows or macOS installs them, else `microsoft-edge` / `google-chrome` / `chromium`
  on PATH; without one the default browser opens a tab as before. `--open-mode tab` keeps the tab.
- **Installable.** The page names `manifest.webmanifest` (standalone, dark theme colour) and icons in
  `viewer/icons/` (192, 512, maskable 512, a 180 Apple icon, a 32 favicon, `calliope.ico`), drawn from
  the header's gold monogram. `tools.serve` serves them beside the fonts (`calliope.server.web.STATIC`);
  every other path stays 404.
- **Shortcuts.** `install-calliope-shortcut.cmd` (`tools/serve/shortcut.ps1`) puts 「Calliope」 on the
  Desktop and in the Start menu with the icon. It runs `start-calliope.cmd` minimized, so the server's
  console waits in the taskbar and only the app window shows. Closing the window leaves the server
  running until its console is closed.
- **The picker.** The Haiku / Sonnet switch sits at the right of the AI toggle's row (under it on a
  phone) and dims while the toggle is off; the row's hint no longer repeats the cost the switch shows.

**Tests.** `tests/tools/test_serve_start.py` (the browser search, the app command, the tab fallback,
the shortcut files and the icon); `tests/server/test_web.py` (the manifest and its icons, the `.ico`;
other icon and manifest paths are 404). Edge was found by the Windows `.venv` on the owner's machine;
the shortcut script was parse-checked but not run (it writes to the Desktop and Start menu).

## 2026-12-05 — Harness rev. 24: sentences marked as facts or inferences (branch `agent/rev24`)

**Why.** The owner wants the commentary to lead with its deciding reasoning and fold the plain facts
(2026-12-05). The sentences' classes could not say which is which. A causal sentence ("○ 때문에 △를
잃는다") is `sourced` by the guide's rule, like a bare fact. On the demo game 71 of Haiku's 78
sentences and 59 of Sonnet's 64 were `sourced`. The tier-2 messages ask for the deciding cause
first ("결정적 원인을 먼저 쓰고"), but tier 1 — 21 of a game's 24 commented moves — has no such
instruction.

**What.**
- **Sentence kind.** A sourced sentence may carry `kind`:
  - `fact`: what one source states — the board, a score, a line, a rank, a capture.
  - `inference`: cited facts tied into a why or a because.
  - The server checks the value (S1), keeps it on sourced sentences and drops it on an
    interpretation (`calliope.agent.sentences.SENTENCE_KINDS`, the submit schema, the stored
    record).
  - It is not a check of the reasoning. The existing checks of numbers and sources are unchanged.
- **Harness rev. 24.** Rev. 23 with:
  - `harness_guide_v7`: the kinds, with examples, and "the deciding inference first".
  - `harness_tier1_v6`: each move's first sentence is the inference that decides it.
  - `harness_v9`: the writer and submit steps ask for the deciding cause as an inference; the
    submit format and the tier-1 task name `kind`.
  - `kind` in the codes-only submit schema (`KINDS = (24,)`).
  - The default stays rev. 23 until rev. 24 is measured.
- **Viewer.** A commentary whose sentences carry kinds shows its inferences and interpretations
  first, then the facts folded under 「근거 사실 N개」. Each sentence keeps its number. A record of
  facts only shows them; an older record is drawn as before. An inference is not dimmed as a
  restatement of the verdict.

**Tests.** `tests/agent/test_rev22_speed.py` (rev. 24's tables, prompts and schemas),
`tests/agent/test_commentary.py` (S1 on a kind, the kind kept on sourced sentences only),
`tests/viewer/test_viewer_models.py` (the order and the fold).

**Score rows.** `rev24-kinds-claude-1`, `-2` and the controls `rev23-control-kinds-1`, `-2`, all at
7b2e2b5 on Haiku 5.5 (Claude API), each pair run at the same time. The API was slow that hour
(706–1,392 s a game for both revisions alike).

| | rev. 24 (two runs) | rev. 23 controls (two runs) |
|---|---|---|
| tier-2 wrong sentences (M1b, per 100) | 4.35, 2.27 (3 of 90) | 8.89, 11.36 (9 of 89) |
| tier-2 M2b | 0.667, 1.0 | 0.833, 0.667 |
| tier-2 score | 4.17, 4.67 | 4.33, 3.83 |
| tier-1 M1b | 0.0, 5.88 | 0.0, 5.88 |
| cost, whole run | $0.177, $0.187 | $0.167, $0.177 |

No regression. Fewer wrong tier-2 sentences (3 of 90 against 9 of 89; Fisher's two-sided p = 0.08,
so not shown to be better). Earlier rev. 23 runs had 6 of 89. Cost is the same.

**The marks.** The two rev. 24 runs' 84 accepted commentaries had 284 sentences:
- 165 facts, 100 inferences, 19 interpretations; no sourced sentence went without a kind.
- 83 of the 84 open with an inference, and every inference cites two sources or more.
- Read by hand: 8 facts carry a causal word ("~지만", "~면서"), and most of them set two facts side
  by side. 20 inferences have no causal word but tie a move to its consequence ("~여서", "~면 … 열린다").
- The sentence-by-sentence table went to the owner for review.

Two judging sessions of `rev24-kinds-claude-1` part 1 failed the audit: they listed or wrote outside
the judging folder (their own scratchpad). Their files were set aside under `discarded-part01` and
`discarded-part01b`, and a third fresh session passed.

## 2026-12-06 — Rev. 24 is the default (branch `agent/rev24`)

The owner reviewed rev. 24's marks and its score rows (2026-12-06) and asked for it as the default.
The web app (`tools.serve`, `DEFAULT_HARNESS_REVISION`) and `python -m tools.rx score` now run rev.
24; `--harness-revision 23` keeps the previous one. The rows behind it are `rev24-kinds-claude-1`,
`-2` against `rev23-control-kinds-1`, `-2` (above).

**Tests (2026-12-06).** In WSL: `tests/agent` (without `test_digest.py`), 988 passed. The rest of
`tests` (without zstd), 1,406 passed and 38 skipped. The failures:
- `tests/tools/test_calibrate_curve.py`: 2 failed and 2 errors, which fail the same way without these
  changes.
- `tests/facts/search/test_uci_adapter.py::test_no_readyok_and_no_bestmove_after_stop_raise`: failed
  once under the full run's load; it passed three times alone and on `main`.

## 2026-12-06 — The launcher replaces an older running server; the progress card rises once (branch `agent/relaunch`)

**Why.** After the Sonnet and rev. 24 merges the owner's app showed no model picker. A server
started on 2026-12-05 21:29 was still running, and the shortcut only opens a window onto a running
server. The viewer is read per request, but the server's code was the old one, so there was no
`commentary_models` and rev. 23 was still the default. Separately, the progress card rose in again on
every poll, because each two-second update redrew the whole card.

**What (UI-6).**
- **The running server says what it is.** `tools.serve` sets `Server.about` to
  `{"version", "pid"}`. `version` is `code_version()`, a digest of the Python sources under
  `src/calliope`, `tools/serve`, `tools/rx` and `tools/mcp`. The game listing then carries
  `server: {version, pid, busy}`; `busy` is any analysis or commentary queued or running
  (`Server.busy`, `CommentaryJobs.active`).
- **`--open` with a server already answering** (`replace_older`):
  - It opens that server when its version is this code's.
  - It also opens it, saying so, when an older server is analysing or commenting a game. An older
    server that names no `busy` is asked per game.
  - Otherwise it stops the older server and starts this one. The pid comes from the listing, or for
    a server that names none, from the port's listener (`netstat -ano` on Windows, `lsof`
    elsewhere).
  - If the older server cannot be stopped within 10 s, it opens it.
- **The progress card.** The same game's card is updated in place (eyebrow, count, bar, status line,
  notes). It rises in once and its bar grows smoothly.

**Checked on the owner's machine.** The shortcut replaced an older server (pid 23288 → 20976). A
second launch kept the current one, and the commentary route answered 200. A first shortcut
launch against the server without a version left it running for a reason not found; the same
command run with logging replaced it. A first build reused the name `listing` in `do_GET`, which
broke the commentary route (`UnboundLocalError`); `tests/server/test_commentary_route.py` fails on it.
It was renamed before this commit.

**Tests.** `tests/tools/test_serve_start.py` (the version, the replace / busy / stuck outcomes, busy
from the listing or per game, the listener from `netstat`), `tests/server/test_web.py` (the listing
names the server and turns busy with a queued game). In WSL, `tests/server`: 199 passed, 1 skipped;
`tests/viewer`, `tests/tools/test_serve_start.py`, the package boundaries passed.

## 2026-12-06 — One lead a move; the code commentary in Korean (branch `agent/one-card`)

**Why.** In the owner's latest game (175 plies) the AI commented 45 moves, and the other 130 showed
only the grade badge, the evaluation line and an English engine explanation. The owner asked
Codex (GPT-6.2-Astra) and Antigravity (Gemini 4 Hydrogen) for the most natural way to join the AI
commentary and the code commentary so that fewer moves are empty. Both proposed one card per move
with one lead line and code-written Korean sentences for the quiet moves, with no new model calls.
A count of the 130 moves found code material for 62: 1 followed-line note, 49 with engine claims
and 12 captures, castlings or promotions. The other 68 had only an evaluation, 43 of them in runs
of three or more. The owner approved that direction (2026-12-06) and asked for the code commentary
in Korean too.

**What (KO-1, the code commentary in Korean).**
- The viewer reads each segment of `calliope_result_v1` back through `phrases_en_v1`.
  `PHRASES_KO` pairs every key of `src/calliope/reasoning/render/phrases/en.toml` (one English
  variant each) with a Korean form. The English is matched against the variant, the slot values are
  checked (a numbered move, a line without a clause, "the knight on f3", "3 points", a known reason
  or claim name) and put into the Korean form. A particle written `{slot:을}` follows the value's
  last sound. The entry with the most fixed words is tried first, because a slot can swallow
  another variant's words. A segment that does not read back keeps its English.
- The phrasebook, the reasoning build and the stored documents are unchanged. A Korean phrasebook
  in the build would change `build_digest`, the analysis cache key, and every stored analysis would
  have to run again.
- The engine explanation is folded at the end of the card as 「엔진 설명」, in Korean with its
  board references, and the English sits under 「영어 원문」.

**What (KO-2, one lead a move).**
- A move the AI commented opens with the AI card, as before. Any other analysed move opens with one
  code line under the evaluation, tagged 「자동 설명」, 「구간 요약」 or 「진행 참고」 (`codeLead`). It
  takes the first of these that applies:
  1. The followed-line note.
  2. The engine's claims and label in Korean. A claim that only says "it gives check" yields to
     the board's account, which names what was taken.
  3. What happened on the board: a capture (the piece read from the position), castling, a
     promotion, a check or mate (`eventKo`). The move in words is then not repeated above it.
  4. A quiet move. Alone, it gets "the engine's move" with its standing, "close to the engine's X"
     (a loss of at most 20 of 1,000 expected points) or "the engine preferred X". In a run of three
     or more quiet moves, each move shows one line for the stretch: its moves, how the evaluation
     moved, and how many moves were the engine's. A move whose loss shows adds the engine's move.
- The AI panel no longer says 「이 수에는 AI 해설이 없습니다」 on an analysed move; only the link to
  the next AI commentary stays. The followed-line note moved from the AI panel to the lead.
- In the owner's game every one of the 130 moves now has a lead: 36 claims, 26 board events, 24
  quiet moves alone, 43 in stretches and 1 note. All 378 segments of the game read back in Korean.
- Fixes found on the way:
  - A global `.seg` rule from UI-1 drew a box around every English segment.
  - Rev. 24's sentence numbers started at 0, because `counter-set` applies after the increment.

**Tests.** `tests/viewer/test_viewer_ko.py` (with `check_ko.js`) checks four things:
- The table pairs every key of `en.toml` with its own variant and adds no slot.
- Every phrase, filled with sample values, reads back without English, and so does every segment of
  the corpus documents.
- Particles follow the last sound.
- Each kind of lead comes out on a synthetic game: the AI's moves, isolated quiet moves, a stretch
  of three, castling, a claim, a note, a bare check claim, a capture and a promotion with check.

`tests/viewer/test_viewer_models.py` now checks the first shown number. In WSL, `tests/viewer` and
`tests/server/test_web.py`: 78 passed, 1 skipped. The owner's game was checked in the desktop and
phone layouts. No score row: a viewer-only change, and the harness and its prompts are unchanged.

## 2026-12-06 — The same rows on every move (branch `agent/steady-card`)

**Why.** Paging through the moves, the owner had to look up and down: the code line sat under the
evaluation, while the AI commentary sat lower, under the panel's bar. Some moves also had a label
sentence, a 「다음 AI 해설 보기」 box or no evaluation row (when the move was the engine's).

**What (UI-7).**
- Every analysed move has the same rows in the same places:
  1. The title with its badges, the move in words, and one evaluation row. The evaluation row shows
     the played move's score beside the engine's move, or 「엔진 최선수」 when they are the same, or
     「판정 보류」 with its reason.
  2. The panel bar (now 「해설」). 「다음 AI 해설 →」 sits in the bar at the same place on every move,
     with 「근거 보기」 left of it on an AI move.
  3. One card: the AI's, or the code's built the same way, with its tag where the AI card names its
     source (「자동 설명」 / 「구간 요약」 / 「진행 참고」 · 「엔진 데이터」), its line where the AI's first
     sentence is, and a neutral bar. A loading line or an error goes under the card.
  4. 「엔진 설명」, folded, last.
- The label sentence under the evaluation is gone. The engine's account in Korean still tells it, and
  the badge names the label.
- The panel shows for any result document, not only with the AI. A move the analysis did not reach
  still says 「이 수에는 AI 해설이 없습니다」.

Checked on the owner's game: 16.Nd4 (code card), 17.Bb2 (AI card), 4.d4 (stretch) and 1.e4 (the
engine's move) have their title, evaluation, bar, card head and first line at the same heights. Only
「엔진 설명」 moves, with the card's length.

**Tests.** `tests/viewer/test_viewer_ko.py::test_every_move_has_the_same_rows` checks one evaluation
row on each move (the engine's move, 「엔진 최선수」, 「판정 보류」) and that the code card is built as
the AI card is, head then sentence list. In `tests/viewer/test_viewer_commentary_job.py`, the panel
is now drawn with the game, so one more body write comes before the server answers (≤ 3). In WSL
`tests/viewer`: 44 passed. No score row: a viewer-only change.

## 2026-12-06 — Opening names and tablebase verdicts beside the moves (branch `agent/context-data`)

**Why.** The owner asked Codex (GPT-6.2-Astra) and Antigravity (Gemini 4 Hydrogen) whether prior
data could fill the missing positional commentary, with the data itself as the evidence. Both put
opening names and endgame tablebases first: they are certain, cheap and offline-capable. Reference
games, cited for their plans, came second, after an experiment. Astra probed the owner's game: the
opening table names it up to 3…Qa5 (Scandinavian Defense, Main Line), and Syzygy shows that after
63…Qxh8+ the move 64.Kxh8 drew while the played 64.Kf7 lost. The owner approved step 1
(2026-12-06).

**What (CX-1).**
- `calliope.server.context` builds `calliope_context_v1` for a game:
  - `openings`: each ply that reaches a newly named position of lichess-org/chess-openings (CC0
    1.0). The table is `src/calliope/server/data/openings.tsv`: 3,865 positions keyed by EPD, so
    transpositions are named too. `tools/serve/build_openings.py` builds it from the source files at
    a pinned commit (`48a8c0e`).
  - `tablebase`: for positions of at most 7 pieces without castling rights, the first verdict
    (`entry`) and each ply after which its mover's verdict is worse (`drop`), with up to three moves
    that kept it. Results are absolute (`white_win`, `white_cursed`, `draw`, `black_cursed`,
    `black_win`). Checkmate, stalemate and bare material are read from the board, not asked.
  - The prober is the Lichess tablebase API (one request at a time, a minute's wait on 429, each
    answer kept under `DATA/tablebase`) or a folder of Syzygy files (python-chess).
    `tools.serve --tablebase lichess|PATH|off` picks it (env `CALLIOPE_TABLEBASE`, default
    `lichess`).
- `GET /api/games/<id>/context` returns it. It is kept as `games/<id>/context.json` once whole: an
  answer with a tablebase error is not kept, and another version or another tablebase source is
  built again. A finished analysis builds it in the background (`Server.analysis_done`, now wired
  whether or not the AI commentary is on). The first build of the owner's game made 85 sequential
  requests and took 86 s; later reads are immediate.
- The viewer fetches it after the result and shows a dashed block under the move's card, at the
  same place on every move. Each line carries its source as a tag with the source in its tooltip:
  - 「오프닝」 「스칸디나비안 디펜스: Main Line (B01)」. About 70 opening families have Korean names;
    the variation stays as the table writes it.
  - 「테이블베이스」 「남은 기물이 7개라 이제 테이블베이스로 결과가 정해진다: 무승부.」
  - 「테이블베이스」 「이 수 전에는 무승부였지만, 이 수 뒤에는 흑 필승이다. 64.Kxh8을 두면 무승부를
    지킬 수 있었다.」
- The opening line names the latest named position on every move up to the last named one, so a
  move between two named positions keeps its name. The owner found the first build showing it
  only on the named moves: on 3.Nc3 it was gone, and on 3…Qa5 it came back.
- On the owner's game: 4 opening marks (plies 1, 2, 4, 6) and 6 tablebase marks (entry at ply 91,
  drops at 95, 116, 119, 120 and 127).
- The AI commentary does not read the context yet. Giving it to the writer is a harness change and
  needs a score run.

**Review (2026-12-06).** Codex (GPT-6.2-Sol) found one blocker; Antigravity (Gemini 4 Hydrogen)
found none. Both confirmed the Lichess perspective and the sign of the suggested moves. Applied:
- **Blocker (Codex): the local tables ignored the halfmove clock.** WDL assumes a fresh fifty-move
  count. `SyzygyTablebase.category` now checks a win or loss against `halfmove_clock + |DTZ|`
  (over 100: a cursed win or blessed loss). Automatic draws (75 moves, a fifth repetition), mate,
  stalemate and bare material are read from the board before any table, for the position and its
  alternatives alike.
- **Drops under the fifty-move rule (both).** A drop compares what a verdict is worth (`EFFECTIVE`:
  a cursed win and a blessed loss count as draws), so a cursed win becoming a plain draw is no drop.
  A win becoming cursed still is.
- **Blocking (both).** A kept context is served before any lock, and builds take a lock per game;
  the Lichess prober stays serial. Before, one game's build, or its 429 waits, held every request.
- **Failures (both).** `http.client.HTTPException` (a truncated reply) is caught with `OSError` and
  `ValueError`. The marks found before a failure are returned with the error, and the context is not
  kept, so the next request resumes from the kept answers. Only an answer of the API's shape is
  kept, and it is written atomically.
- **Invalidation (both).** A stored context records the prober's `identity`: `lichess`, or for
  local files `syzygy:<count>:<digest of the table names>`. Other tables rebuild it. The answer
  cache ignores the move number, which changes no verdict.
- **Openings (Codex).** One name under two codes (1.Nf3 A04, 1...Nf6 A05) is told at each.
- **Viewer.** The keep moves are joined with 「또는」 (Codex). The cursed verdicts read as nouns, 「50수
  규칙상 무승부(흑 우세)」 (Antigravity). The entry no longer says 「이제」, since a game can start in an
  ending (both). The block sits right under the card, before 「다른 해설」 (Antigravity). `openJob`
  drops a result that arrives after another game was opened (Codex).
- **Privacy (both).** The default stays the Lichess API, which the owner chose for step 1. The
  server now says at start that endgame positions of seven pieces or fewer (FEN only) go to
  `tablebase.lichess.ovh`, and how to keep them local (`--tablebase off` or a Syzygy folder).
- `VERSION` 2: contexts kept before the review are rebuilt. The owner's game rebuilt the same marks
  in 95 s.

**Tests.** `tests/server/test_context.py` covers:
- the table, a transposition, and the Scandinavian names;
- a drop with the move that kept the draw, a single entry with no probe of a finished position, no
  probe of a large position;
- the Lichess prober's kept answers and its wait on 429, a tablebase error told and not kept;
- the route: 404, built, kept, and built again for another source.

After the review, the tests also cover:
- the two codes under one name, and a drawn category changing (no drop);
- an error after verified marks, with a truncated reply;
- the local tables against the halfmove clock and the 75-move rule;
- a kept context served while the builders are held.

`tests/viewer/test_viewer_ko.py::test_prior_data_reads_as_its_source_says` checks the Korean lines,
their source tags, a cursed verdict and the escaping. The launcher test's stand-in server gained `analysis_done`. In WSL,
`tests/viewer`, `tests/server`, `tests/tools/test_serve_start.py` and the package boundaries: 282
passed, 1 skipped (after the review). The owner's game was checked in the browser (3…Qa5, 46.Kxe5, 64.Kf7). No score
row: the harness and its prompts are unchanged.

## 2026-12-06 — The reference-game experiment, RG-0 (branch `agent/refgames`)

Step 2 of the positional-data plan. Ten quiet middlegame positions of the owner's game were matched
against 93,903 Lichess broadcast games (September to November 2026) and 98,984 games of players
rated 600–1200 (the head of the November dump). The record is
[`rx-evidence/reference-games-2026-12-06.md`](rx-evidence/reference-games-2026-12-06.md).

The nearest broadcast references' moves, played in the user's positions, were good 6 times in 29
references, against 1 for random references of the same material (mean loss 21 cp against 233).
But only the three opening-phase positions had a reference close enough. From ply 25 on, the
unbalanced material of a 750-rated game left few or no candidates and no move that transferred.
The amateur games covered such material, but their moves lost 190 cp on average.

The scripts are `tools/refgames/experiment.py` (the scan, the matching and the engine transfer),
`report.py` (the numbers and a blind packet) and `amateur.py` (rated games from a dump head,
Python 3.14's `compression.zstd`). They are experiment code, not product code. The data stays
outside the repository. No tests: experiment code, not run by the app. No score row: no harness
change.

## 2026-12-06 — RG-1: references from the whole broadcast archive, checked by the engine and rated blind (branch `agent/refgames`)

RG-0 repeated with the owner's corrections:
- one position a game, eight nearest games kept;
- a reference stands only when one of its side's next four moves is sound in the user's position;
- the whole Lichess broadcast archive (82 months, about 1.34M games, `tools/refgames/fetch.py`);
- 21 positions of the owner's game and 20 held-out club positions (1800–2200), without limiting
  them to open games.

Club positions had a standing reference in 17 of 20. A blind review of 108 references
(`score_blind.py`) found standing ones usable 57% (Codex) and 34% (Antigravity) of the time,
against 12% and 0% for random references of the same material. The record, with the raters'
reasons and the next filters, is in
[`rx-evidence/reference-games-2026-12-06.md`](rx-evidence/reference-games-2026-12-06.md).

No tests: experiment code, not run by the app. No score row: no harness change.

## 2026-12-06 — PX-D: a design for positional commentary from reference games (branch `agent/positional`)

After RG-1, the owner asked for a separate harness that comments the user's positions from opening
names, reference games and endgame data. The design is [`agent-px-design.md`](agent-px-design.md),
rev. 1. It follows the owner's direction of 2026-12-06:
- the card describes the position and how similar master games went on, never the user's later
  moves (they are left out of the packet);
- a reference's fit is lenient: RG-1's engine gate is dropped, and only a blunder in the reference
  game itself, or a shared theory line, removes a reference;
- no positional card where the game is decided or below eight pieces.

The order is P0 (a local index of the broadcast archive, measured on RG-1's queries), P1 (the
selection, the packet and the writer), P2 (the route and the viewer's card) and P3 (a blind review).
The owner answered Q1–Q6 the same day (rev. 2). The run goes in parallel with the AI
commentary. The first draft writes with no checks or constraints after the answer: what rev. 1's
string checks would have caught is only recorded, for the blind review. The other answers follow
the recommendations. No code, so no tests. No score row: no harness change.

## 2026-12-06 — PX P0: the reference index and its measurement (branch `agent/positional`)

PX-D §9, step 1:
- `tools/positional/index.py` builds a local SQLite index of the broadcast archive and queries
  it: one position a game, RG-1's distance, lenient material, the shared-line filter.
- `filters.py` is filter 1: the reference side's blunders in the shown plies.
- `measure.py` measures the index on RG-1's 41 queries.

The index:
- holds 658,008 games (both players 1800+) and 25.6M positions;
- is 3.45 GB, built in 10 minutes on 14 processes;
- answers a query in at most 1.6 s at the 2000 floor.

At that floor, every query position had five references after filter 1. Close references (within
20) were found for 14 of 20 club positions and 5 of the owner's 11 positions with eight or more
pieces. The numbers are in [`agent-px-design.md`](agent-px-design.md) §11.

The design's §3.1 and §3.3 hold as written, with two changes:
- positions are sampled every second move of each side;
- records with an illegal move are left out.

Tests: `tests/tools/test_positional_index.py` (8): the packing and sampling, the distance, the
lenient materials, the query's one position a game, the floor, the shared-line filter, held-out
games, lenient material finding a pawn-down position, filter 1 on a scripted engine, and the illegal
record left out. No score row: no harness change.

## 2026-12-06 — PX P1: the selection, the packet and the writer (branch `agent/positional`)

PX-D §9, step 2:
- `tools/positional/packet.py` chooses a game's positions (§2) and builds each one's packet: the
  board, the move that led to it, the stored evaluation and best move, `pawns_v1`, the kings,
  the material, the opening, and five references with their differences.
- `writer.py` sends one request a position, four at a time, to Haiku 5.5. It stores the cards as
  written in the game's `positional.json`, with the facts rev. 1's checks would have caught,
  recorded only.
- The guide is `positional_ko_v2.md`. v1 is kept as the first run's.

The design changed in one point: one request a position, not a game. One request a game repeated
itself up to its 16k-token limit (PX-D §4, §12).

On the owner's game:
- nine cards, at plies 7–89, each citing a reference with its players and moves;
- $0.014, 51 s;
- four runs in all, about $0.045.

Faults left for P3: labels in two cards, years not given in two, cards longer than asked. The
record is PX-D §12.

Tests: `tests/tools/test_positional_writer.py` (6). No score row: no harness change.

## 2026-12-06 — PX P2: the positional cards in the app (branch `agent/positional`)

PX-D §9, step 3. The owner asked for P2 before the design's review.

- **The server:**
  - `GET` and `POST /api/games/<id>/positional`;
  - the cards start with the AI commentary, on its model;
  - `busy()` counts their run.
- **The runner:**
  - `tools/serve/positional.py` runs `tools.positional.writer`, one game at a time;
  - it keeps the cards in the game's `positional.json`, and does not write current cards again
    unless forced;
  - it is off without the index.
- **The viewer:**
  - 「국면 해설」 after the card and its prior data;
  - ◇ on the moves with a card, and 「다음 국면 해설 →」;
  - a line while the cards are written.

The reference board (§6) is not done. Checked in the browser on the owner's game. The record is
PX-D §13.

Tests: `tests/server/test_positional_route.py` (5), `tests/viewer/test_viewer_positional.py` (2).
In WSL, the viewer, server, launcher and positional tests: 303 passed, 1 skipped. No score row: the
harness is unchanged.

## 2026-12-06 — PX guide v3: positions and ideas, not restated data (branch `agent/positional`)

The owner asked, by the prompt alone, for less restating of the data (the engine's numbers, counts,
castling rights). They asked for more on the position's meaning and on the reference games' ideas.
`tools/positional/prompts/positional_ko_v3.md` is the writer's guide. It:
- asks what is at stake and what the reference was after;
- lists the sentences to avoid;
- forbids labels in the text and English chess words;
- bounds a card at 600 characters.

On the owner's game, after three runs ($0.050), there are nine cards:
- 350–525 characters each;
- no labels in the text;
- the engine's verdict only where Black clearly stands better.

Record: PX-D §14. Tests: the positional writer and route tests pass unchanged. No score row: the
harness is unchanged.

## 2026-12-06 — PX P3: the blind review of the positional cards (branch `agent/positional`)

PX-D §9, step 4. The cards: 29 cards, 192 sentences, from four games.
- The owner's game, two August 2026 club games and a 1000-rated Lichess game.
- All written by guide v3 on Haiku 5.5. The three new games cost $0.037.

Codex (GPT-6.2-Sol) and Antigravity rated every card blind.

| Criterion | Result |
| --- | --- |
| Wrong sentences, per 100 | 17.7 and 14.1 (both raters: 12.0), above the pass mark of 10 |
| Invented games, moves or players | none |
| Cited references rated yes by at least one rater | 20 of 30, above the half the mark asks |
| Cards read as a prescription by both | one: "~해야 합니다" (the mark asks for none) |

The errors are misread boards: which piece attacks or defends what, and moves that cannot be
played. Proposed next, for the owner:
- attack and defence facts from the fact engine in the packet;
- the engine's best move left out, or not commented on.

Record: PX-D §15.

Changes for the review:
- `tools/positional/review.py`: the packet and the scoring;
- the writer leaves out a game's own record;
- filter 1 starts the engine afresh at each position (`ucinewgame`), so its verdict no longer
  depends on earlier searches.

Tests: the own-record exclusion (`tests/tools/test_positional_writer.py`). No score row: the
harness is unchanged.

## 2026-12-06 — PX guide v4: the board's relations in the packet, plans over moves (branch `agent/positional`)

The owner's follow-up to P3.
- **The packet:**
  - it lists the board's relations, computed by code: attacks and defences, undefended and
    pinned pieces, each piece's reach, the kings' squares and a check;
  - it no longer gives the engine's best move.
- **Guide v4:**
  - it asks for strategy and activity;
  - in this position, plans and squares, not moves to play;
  - moves only as the reference games played them;
  - relations only as listed.

The same four games: 29 cards, $0.053. Codex rated them blind again. The Antigravity rater was
stopped at the owner's word.

| Codex | v3 | v4 |
| --- | --- | --- |
| Wrong sentences, per 100 | 17.7 | 8.5 (within the mark of 10) |
| Invented | 0 | 0 |
| References rated yes | 18 of 30 | 16 of 29 |
| Cards read as a prescription | 3 | 2 |

Most remaining errors retell the reference games' moves wrongly. Record: PX-D §16.

Tests: `tests/tools/test_positional_writer.py` covers:
- the relations on two boards;
- the packet without later moves or the best move;
- the recorded facts.

21 positional tests pass. No score row: the harness is unchanged.

## 2026-12-06 — PX guide v5: the references' plies in detail, whose turn it is (branch `agent/positional`)

§16's two proposals, at the owner's word:
- each reference ply written with its piece, squares and capture, and the board after the plies;
- the relations open with who is to move;
- guide v5 rules on retelling references and on turns.

The four games again: 29 cards, $0.062. Codex rated them blind: 8.5 wrong sentences in 100, the
same as v4, none invented. References: 17 yes, 11 weak, 1 no. Two cards read as predictions of
Black's plan.

The turn errors and most mis-ordered moves are gone. Readings the packet does not settle remain,
such as a file's occupants, a pawn's cover and counts. Record: PX-D §17.

Tests: the detailed plies (en passant, castling, promotion, capture) and the turn line, in
`tests/tools/test_positional_writer.py`. 23 positional tests pass. No score row: the harness is
unchanged.

## 2026-12-06 — PX: Sonnet 5.5 as the writer, reviewed (branch `agent/positional`)

At the owner's request, Sonnet 5.5 wrote the four review games' 29 cards with guide v5, for
$0.582. Codex rated them blind.
- Wrong sentences: 10.1 in 100, against Haiku's 8.5. None invented.
- References: 19 yes, 11 weak, none no.
- Prescription: four cards read as predicting a plan.

No gain in accuracy at nine times the cost, so Haiku 5.5 stays the default. Record: PX-D §18.
No code change. No score row.

## 2026-12-07 — PX: a card at every position, one or two sentences, in the code card's shape (branch `agent/positional-every`)

The owner asked for short cards, in the shape of the move's other cards, at every move.

| Part | Change |
| --- | --- |
| Selection | every position §2 allows (no spacing, no cap) |
| References | 20 nearest a position; a game not given again within 8 plies; filter 1's verdicts cached and split between two engines |
| Writing | six consecutive positions a request, eight at a time, effort `low` |
| Guide v6 | one or two sentences, the core first, a reference's idea only when it fits, no repeats of the previous card |
| Viewer | the card as a `code-one` card; the ◇ marks and the jump button gone |

On the owner's game: 76 cards in 129 s for $0.063. Cards run to a median of 103 characters; 30
cite a game. Record: PX-D §19.

Tests:
- the batch writer: consecutive batches, a broken batch, a missing item;
- the reference repeat rule;
- the card's shape and a card without a cited game.

27 positional tests pass. No score row: the harness is unchanged.

## 2026-12-07 — UI-8: the key moments in the move list; the commentary at a glance (branch `agent/ui-compact`)

The owner asked for two changes:
- the 「핵심 장면」 panel removed, or folded into the move list;
- the whole commentary readable without scrolling.

- **The key moments.** The panel above the commentary is gone. `keyMoments` is unchanged; its
  moves are tinted and bold in the move list (`.mv.key`), and the title says 「핵심 장면」. The
  grade symbol and the AI dot stay as they were.
- **Spacing.** The commentary column is tighter:
  - smaller paddings and the move's title at 26 px instead of 30;
  - the cards' margins and paddings;
  - sentence spacing and line height (1.75 → 1.65).
- **The finished run's line** ("AI 해설 완료 · 저장 2수 · $0.07") moved behind 「⋯」. The line
  under the bar shows only while a run is queued, running or failed.

Checked in the browser at 1536×816, the owner's window at 125% scaling. On the game of the owner's
screenshot (10.Ng5), the AI card, the positional card, 「다른 해설」 and 「엔진 설명」 fit without
scrolling.

Tests: the commentary job test now finds the finished line in the menu. 48 viewer tests pass. No
score row: the harness is unchanged.

## 2026-12-07 — PX: v6's blind review and the code reviews (branch `agent/px-review-v6`)

The owner asked for a blind review of the v6 cards and an independent review of the merged PX code
with UI-8.

- **The review tool:** `review.packet` finds the cards' references among the writer's 20 nearest
  games (v6's `QUERY_K`), not 12; its header no longer mentions the best move.
- **Blind review** (Codex, 92 cards on two games): 15.5 wrong sentences in 100 (v5: 8.5), six
  invented games, 11 of 36 cited references rated yes. Not passed. The invented games are
  neighbouring positions' references cited under the card's own labels, in the batches of six.
- **Code reviews** (Codex, Antigravity): no blocker for Codex; three for Antigravity (a failed run
  stored as done, processes left on shutdown, no bound on the model or the cost). Both list the
  duplicate start, the 12-game search, the split repeat map, malformed cards, `relations()`'s en
  passant and pins, and the viewer's polling.

Record: PX-D §20. No fixes yet. No test change: the review tool's change is in an offline tool. No
score row: the harness is unchanged.

## 2026-12-07 — PX: the code reviews' fixes (branch `agent/px-fixes`)

The owner asked for §20's code findings to be fixed before the next guide.

| Part | Change |
| --- | --- |
| Runs | every request failed: `failed`, the earlier cards kept; some failed: `partial`, written again next time |
| Cost | the server's model only (400 otherwise); no Sonnet cards from a Sonnet commentary; no cache marks; 150 positions and 20 waiting games at most |
| Jobs | one lock for the check and the queueing; the analysis version checked; stop cancels requests and search, closes every engine |
| Privacy | no names, ratings or date in the requests |
| References | widening and the lenient stage count the games left after the filters; the higher rated first at one distance; the user's own line left out by its moves; one pass with shared engines; filter 1 with the game's history |
| Index | built into a separate file; identity with the build time |
| Packet | the book found without `context.json`; attackers that cannot take marked; en passant; pinned reach |
| Viewer | one poll a game with retries, drawn only on change; refresh reads the cards; the sentence split; UI-8's title and words |

Record: PX-D §21. Dry run on the owner's game: 176 s on an idle machine (under a profiler); main took 4.9 min in a measurement on the same day. Times on this PC vary several-fold with load (two runs of the fixed code took 10–13 min under load). The reference search takes 2.5 s for 76 positions; filter 1 the rest (358 verdicts).

Tests: 15 new (the index's widening and order, the own line, the build; filter 1's history; one
pass over two engines; malformed items and a failed run; the packet without names and the book
without a context; en passant and pins; concurrent starts; a failed run keeping cards; a partial
run; the queue bound and stop; engines closed on stop; the sentence split). No score row: the
harness is unchanged.

## 2026-12-07 — PX: guide v7, labels per position, engine games left out (branch `agent/px-v7`)

The owner asked whether vaguer cards, led by a similar game's idea, would read better.

| Part | Change |
| --- | --- |
| Guide v7 | a fitting reference's idea first, the position in broad terms, square facts only as the packet states them |
| Labels | `P76-R1` per position in the packet; a card keeps only its own position's |
| Index | TCEC games (engines) left out of the query and new builds |
| Review | a usefulness rating; older cards' references found again |

Blind review, v6 and v7 mixed on the same two games (Codex): wrong sentences 14.2 → 13.2 in 100;
games from other positions 6 → 0; references yes 15 of 36 → 30 of 60; prescriptions 4 → 1. Board
errors stayed at 26 (castling, material, references' moves in words). Record: PX-D §22.

Tests: labels and own cites, engine games, the review's split and score (4 new). No score row: the
harness is unchanged.

## 2026-12-07 — PX: guide v8, the position's facts as a computed summary (branch `agent/px-v8`)

The owner saw that most errors were in the cards' own reading of the position.

| Part | Change |
| --- | --- |
| Packet | a summary: castling from the game's moves, the material balance in words, passed pawns, queens; a reference's checks spelled out |
| Guide v8 | those facts only as summarised; no sweeping verdicts; one reference move as written; 「~다」 endings, Korean only |

Blind review, v7 and v8 mixed on the same two games (Codex, one session): wrong sentences 17.0 →
6.8 in 100, under the mark of 10; reference sentences 18 → 4 wrong. Prescriptions stayed at five
cards and references at about a third rated yes. The same v7 cards were rated 13.2 in §22's
session: the rater varies between sessions. Record: PX-D §23.

Tests: the summary (castling, material, passed pawns) and a reference's checks (2 new). No score
row: the harness is unchanged.

## 2026-12-07 — PX: guide v10, the large view only (branch `agent/px-v10`)

The owner: the card is for long-term strategy and the flow of similar games; the square-level facts
added since v4 drew it into the move commentary's kind of sentence. v9 (§24) was not merged.

| Part | Change |
| --- | --- |
| Packet | the position in the large, in Korean (phase, kings, material and engine in words, pawns by wing, structure by file, files); the references as computed flows (routes, breaks, captures, checks, material); relations, summary and ply-by-ply detail no longer sent |
| Guide v10 | the large view and the references' plans; flows over several moves as computed; no square-level facts, next moves or prescriptions |
| Review | each card's level (strategic, mixed, tactical); "useful" as a plan or the position's character |

Blind review, v8 and v10 mixed (Codex, one session): strategic cards 32 → 79 and tactical 33 → 1,
useful 41 → 74; wrong sentences 7.3 → 13.7 in 100, mostly the references' flows retold out of order
and games taken from a neighbouring position. Record: PX-D §25.

Tests: the large view, a reference's flow, a pawn break, the review's level (4 new, 2 changed). No
score row: the harness is unchanged.

## 2026-12-07 — PX: guide v12, the balance in words, the references' plans without moves (branch `agent/px-v12`)

The owner asked, from v10, to keep away from direct moves and to evaluate the position, its length
unchanged.

| Part | Change |
| --- | --- |
| Guide v12 | the balance in the engine's direction with reasons from the computed features; a reference's plan in words, without moves, order or counts; names by a plain example |
| Writer | three positions a request instead of six |

Blind review, v10 and v12 mixed (Codex, one session): wrong sentences 18.0 → 15.8 in 100, useful
72 → 86, strategic 70 → 78, invented 5 → 2. The largest remaining cause is the packet's "equal
pawns on every wing" read as a symmetric structure (16 sentences). Record: PX-D §27.

Tests: unchanged (51 pass). No score row: the harness is unchanged.

## 2026-12-07 — PX: guide v12 merged; guide v13, the pawns' symmetry computed (branch `agent/px-v13`)

Merged to main as 9f90186: guides v10 and v12 (PX-D §25, §27). Then v13:

| Part | Change |
| --- | --- |
| Packet | whether the pawns are symmetric (same files, same numbers) and which files differ; the "equal pawns by wing" line removed |
| Guide v13 | the symmetry among the computed facts |

Blind review, v12 and v13 mixed (Codex, one session): wrong sentences 15.8 → 15.1 in 100; the
symmetry errors 14 → 0, invented 2 → 0. The references' retellings (about 22) are now the largest
cause, then material read as pieces (4). Record: PX-D §28.

Tests: the symmetry, both ways (1 new, 1 changed). No score row: the harness is unchanged.

## 2026-12-08 — PX: guide v13 merged; the packet reworded, material and the references' flows (branch `agent/px-v14`)

Merged to main as 6db51fa: guide v13 (PX-D §28). Then, the packet's wording only:

| Part | Change |
| --- | --- |
| Packet, material | the points with the pawns, the pieces without them and the pawns, said apart |
| Packet, a reference's flow | castling among the routes in the order pieces first moved; a rook's or queen's straight step named by file or rank; plain advances said not to be breaks; each capture with its square and captor |
| Guide v14 | v13's text under a new name |

Blind review, v13 and v14 mixed (Codex, one session): wrong sentences 20.5 → 14.0 in 100; wrong
captures 14 → 6, plain advances called breaks 4 → 1, ranks called files 3 → 0. An order implied
between a reference's moves (about 11) is now the largest cause. Record: PX-D §29.

Tests: the material said apart, a straight step by file or rank (2 new); the flow's routes, captures
and breaks (2 changed). No score row: the harness is unchanged.

## 2026-12-08 — PX: guide v14 merged; guide v15, the references' changes told together and twelve frames after the opening (branch `agent/px-v15`)

Merged to main as 8a94d38: the packet reworded (PX-D §29). Then:

| Part | Change |
| --- | --- |
| Guide v15 | a reference's changes told as one scene, with five examples, in place of the rule against telling the order; twelve frames with examples for the positions after the opening, a different one from the card before |

Blind review, v14 and v15 mixed (Codex, one session): wrong sentences 10.2 → 12.1 in 100; the order
errors stayed (about 8 → 11); the opening cards still read alike; cards naming one player only 10 →
32. Not to be merged. Record: PX-D §30.

Tests: unchanged (54 pass). No score row: the harness is unchanged.

## 2026-12-08 — PX: guide v16, a reference in one sentence, and castling rights by side (branch `agent/px-v16`)

The owner dropped v15 (PX-D §30) and asked to finish once the wrong sentences are low.

| Part | Change |
| --- | --- |
| Guide v16 | a reference in one sentence, its largest movement only |
| Packet | castling rights by side |

Blind review, v14 and v16 mixed (Codex, one session): wrong sentences 10.9 → 12.6 in 100; the
references were still retold over several moves. Not to be merged. Record: PX-D §31.

Tests: castling rights by side (1 new). No score row: the harness is unchanged.

## 2026-12-08 — PX: closed at guide v14 (PX-D §32)

The owner ended the positional cards' work at guide v14. Main takes the records of v15 and v16
(PX-D §30, §31) without their code; both stay unmerged on their branches.

v14's 92 cards across three Codex sessions: 14.0, 10.2 and 10.9 wrong sentences in 100; useful yes
76 to 85; references yes 37 to 50; prescriptions 2. The references' retellings remain the largest
cause. Record: PX-D §32.

Tests: none, records only. No score row: the harness is unchanged.

## 2026-12-08 — PX: the design document's head brought to the current state (branch `agent/px-docs`)

PX-D opens with the current state: what runs now against the first draft (§0–§10), each part with
the section that changed it; every guide's blind review in one table (v3–v16, on main or not); what
remains. The status line no longer says "not implemented". The design index's PX row is shortened to
the closing and a map of the sections.

Tests: none, records only. No score row: the harness is unchanged.

## 2026-12-08 — PX: the code tidied after the closing (branch `agent/px-cleanup`)

A Claude review of the PX code after the closing (PX-D §32) found code that guide v14 no longer
uses. The state before is tagged `px-v14-closed`.

| Part | Change |
| --- | --- |
| `packet.py` | the packets of v4–v8 removed: `relations`, `summary`, `structure`, `reference_text`, `line_detailed` and their helpers; `select` (§2's spacing, replaced by every position in §19), `references`, `select_all`; the unused `Position.best` and `first` |
| `prompts/` | guides v1–v13 removed; v14 stays |
| `measure.py` | P0's one-off measurement removed |
| `writer.py` | `positions` and `search` split from `plan`; `prompt` without its unused `headers`; the stale header and the guide-history comment |
| `filters.py` | `SHOWN` taken from the packet, so filter 1 judges the plies the packet shows |
| `review.py` | the index opened once and closed; the writer's own search (the moves read from the SAN where the analysis has no UCI, as the writer does; before, the own-line rule was skipped then); each card's position searched once |
| `tools/serve/positional.py` | one status builder for a caller holding the lock (two near copies before) |

The owner's 76-position game gives a byte-identical dry-run packet before and after.

Tests: the review rebuilds each card's packet as the writer sent it (1 new); seven tests of the
removed packets and the spacing removed; 48 PX tests and the server and viewer suites (302 passed,
1 skipped) pass. No score row: the harness is unchanged.
