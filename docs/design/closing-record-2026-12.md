# Calliope — closing record (2026-09-30 … 2026-12-03)

Status: record at the close of the term (`main @ d99a2d8`, with branch `agent/corpus`). It
covers the whole project: from the repository's start (2026-09-30), through the mid-term
presentation (2026-10-21), to the last measurement (harness rev. 20, 2026-11-27). The mid-term
presentation's week-1 criteria and its three-step roadmap are the yardsticks. Every number is
cited from the document that measured it, and where this summary and that document disagree, the
cited document wins. [`redesign-status-and-roadmap.md`](redesign-status-and-roadmap.md) records
the blocks up to ST (2026-10-30). The [change log](agent-changelog.md) records every agent change
since 2026-11-10.

## 1. The term in four periods

| Period | Dates | What was built | Where |
| --- | --- | --- | --- |
| MVP | 09-30 … 10-08 | P8–P12 and G0. These cover a bad move's explanation, the good or only move, evidence and claims, the explanation graph and the deterministic renderer. | tags `legacy-mvp-g0`, `legacy-final` |
| Redesign, the blocks | 10-08 … 10-14 | **Fact engine** F0–F6: positions, lines and engine reports as one tree of facts. **Reasoning** R0–R4: hypotheses, claim graph, plan, guarded renderer. **Grades and labels**: `quality_v2` (rating-aware, calibrated, frozen) and `label_v2`. **Explanation accuracy**: EA, EV, EF, DF. | §2 of the roadmap |
| Redesign, application and agent | 10-12 … 10-30 | **Application**: `calliope_result_v1`, the viewer, the local analysis server, the ply cache. **Agent**: the MCP server for commentary agents (AG1–AG8, MS, CV4, BL, PW, LM, ST), with read and exploration tools, the digest and `board`, propositions and the citation check, the Korean guides, the AI commentary panel and the MCP App. | the roadmap; the index |
| Measured improvement | 10-21 … 12-03 | **Performance**: PF, CC. **Measurement**: RX0–RX4, MH. **Tools and harness**: TO, HS, LT, AF, TB. **Whole-game commentary**: WG. **Review**: RV-1. **Harness**: rev. 9–20. **Web app**: AI commentary on Windows. **Corpus**: the human commentary corpus. | the index; the change log |

**The mid-term presentation (2026-10-21)** demonstrated one moment end to end: 15...Nxf2, read,
evidenced, submitted with citations and shown on the board. Its roadmap had three steps: the
bottlenecks (weeks 9–11), wider commentary (weeks 12–14) and fewer errors (weeks 15–16). It also
proposed checking each step with an A/B/C comparison: engine information, then structured claims
added, then the submission check added.

Size at the close:
- `src/calliope` holds about 32,000 lines: facts 9.0k, reasoning 10.3k, agent 9.8k, server 2.4k,
  results 1.0k;
- `tools/rx` holds 8.9k lines;
- 126 test files hold 39k lines;
- 107 documents are in `docs/design/`.

## 2. The mid-term roadmap against what was delivered

### 2.1 Bottlenecks (proposed for weeks 9–11)

- **A game's analysis time** ([PF-D](application-performance-design.md),
  [PF1](application-pf1-implementation.md), [PF2](application-pf2-implementation.md)). The
  changes:
  - one result store per process;
  - POSITION records kept per process;
  - reservations;
  - the uncached positions surveyed ahead on a second engine.

  On five games (304 plies, empty cache) the time fell from **678.1 s to 233.1 s (−66%)**, with
  answers equal to before (`--compare`).
- **The ply cache's cost** ([CC-D](application-cache-cost-design.md),
  [CC1](application-cc1-implementation.md)). The cache now writes without the replay, keeps loaded
  pairs within a bound and encodes by a plan per type.
- **The commentary run's waits** ([change log](agent-changelog.md), 2026-11-27). The guard's
  token count is skipped under a bound, and game summaries are prewarmed. One rev. 20 run of train
  `hung` fell from 615 s to 453 s. Of that, 88 s came from these waits. The rest of a run is the
  model's own answers (73%).
- **Tokens a request** ([TB-D](agent-tb-design.md)). Each request stays within 100k input tokens:
  a conversation per moment carries the story so far, the fixed prefix is smaller and oversized
  answers are refused.

### 2.2 Wider commentary (proposed for weeks 12–14)

- **Line tools** ([TO](agent-to-implementation.md), [LT](agent-lt-implementation.md),
  [AF](agent-af-implementation.md)):
  - `compare_lines` shows the played, best and game lines side by side, to their ends;
  - `explore`'s line ledger gives captures and net material by side, the end and the standing;
  - `squares`;
  - analysis-first answers at a game position, with each score's source.
- **Whole-game commentary in three tiers** ([WG-D](agent-wg-design.md), harness rev. 12–15):
  - tier 2: the fixed moments, written by the staged harness;
  - tier 1: every other inaccuracy, mistake, blunder or labelled move, written by one batch
    conversation;
  - the rest: written by code.

  The whole-game commentary replaces commentary on one move.
- **AI commentary from the local web app; Windows** (PR #166). `tools/serve` runs the three-tier
  harness on an analysed game from the viewer's panel. The server starts on Windows.

### 2.3 Fewer errors (proposed for weeks 15–16)

- **A measurement that can say no** ([RX framing](agent-reflection-framing.md),
  [RX0-D](agent-rx0-design.md) … [RX2](agent-rx2-implementation.md)):
  - fixed Train, Validation and Test sets, with three fixed moments a game;
  - references whose key causes the owner reviewed;
  - a blind judge;
  - metrics M1–M4 with paired intervals;
  - since TB, one score row per change (`python -m tools.rx score`,
    [`scorecard.jsonl`](rx-evidence/scorecard.jsonl)), judged by judge v2 in a Claude Code session
    (`claude-opus-5-5`).
- **The staged harness** ([HS](agent-hs-implementation.md), rev. 4 onward). Per moment, it asks for
  the facts and the decisive cause in one turn, then writes and submits. Since rev. 8, a code frame
  check runs at submission ([AF-D](agent-af-design.md)). It reached frame check v6 in rev. 18.
- **The causes of wrong sentences, found and fixed by kind:**
  - the overnight independent review [RV-1](review-2026-11-11.md): 53 findings, 39 fixed with
    tests;
  - the [eight-game survey](rx-evidence/eight-game-survey-2026-11-11.md), which found six new kinds
    of wrong sentence;
  - [the 59 wrong sentences of revs. 14–18 by cause](rx-evidence/rev19-wrong-sentence-causes.md):
    63% restated their own cited evidence wrongly. Rev. 19 answered this with a writing turn of
    its own;
  - rev. 20: citations by server-issued codes, and a lighter submission.
- **The mid-term's A/B/C comparison** was run as paired arms on the fixed sets. The result of each
  arm is in §3.2.

## 3. Measurements

### 3.1 The metrics

| Metric | Meaning |
| --- | --- |
| **M1b** | Sentences judged wrong, per 100 sentences. |
| **M1s** | Sentences that state a separate search's result as the analysis's, per 100 (judge v2). |
| **M2b** | The share of a moment's decisive key causes that the commentary explains. A moment without commentary counts as a failure. |
| **Score** | The judge's 1–5 grade of a commentary. |

### 3.2 What each candidate did, in order

| Step | Candidate | Verdict |
| --- | --- | --- |
| [RX2](agent-rx2-implementation.md) | The baseline: an agent with free tool use, guide v8, judge v1 | M2b about **50–55%** (Train, Validation); `on_request` causes fetched 0 of 9 |
| [RX4](agent-rx4-implementation.md) | Lessons learned from failures (`lessons_v1`) | **not promoted**: Validation D − B M2b −0.056 |
| [MH](agent-mh-implementation.md) | Haiku 5.5 as the runner's model, with prompt caching | **adopted**: Validation M2b +0.25 (+0.03 … +0.50) against luna |
| [TO](agent-to-implementation.md) | Brief tool views, `compare_lines` | M2b met; M1b, cost and failed runs missed; kept as the owner's exception |
| [HS](agent-hs-implementation.md) | The staged harness (arm H) | rev. 4: M2b **+0.24 (+0.06 … +0.43)**. **Not adopted**: M1b's upper bound +5.7, above the +2.0 bar |
| [LT](agent-lt-implementation.md) | Line tools v8 with the harness, measured on **Test** | **Not adopted**: M2b +0.083 (−0.167 … +0.333), M1b +4.57 (+0.89 … +8.48) |
| [AF](agent-af-implementation.md) | Analysis-first tools v9, frame check by code, judge v2 | Kept: tools v9, the frame check, judge v2. Closed with Test 2 postponed |
| [TB](agent-tb-design.md) onward | Harness rev. 9–20, one score row each | §3.3 |

Two things in this ladder are themselves results. First, the measurement turned down most
candidates, three of them on the wrong-sentence bar. Second, the harness that is the default
today was kept on that evidence, and not because it was assumed to be better.

### 3.3 The eight games (Train and Validation): 24 moments, judge v2, Claude API, Haiku 5.5

| Score row | Harness | M1b | M1s | M2b | Score | Sentences |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| m8-rev18a-claude | rev. 18 | 9.18 | 0.51 | 0.870 | 4.08 | 196 |
| m8-rev18b-claude | rev. 18 | 7.25 | 0.52 | 0.739 | 4.22 | 193 |
| m8-rev19-claude | rev. 19 | 6.19 | 0.52 | 0.826 | 4.25 | 194 |
| m8-rev19b-claude | rev. 19 | 4.64 | 0.00 | 0.826 | 4.21 | 194 |
| **m8-rev20-claude** | **rev. 20** | **4.57** | **0.57** | **0.870** | **4.33** | 175 |

Tier 1 under rev. 20: M1b 3.03 over 66 sentences, score 3.12.

The six-moment rows of revs. 8–17 range in M1b from 2.27 to 13.04. A single row on six moments is
too noisy to rank revisions. Only the 24-moment rows above are read as a trend.

[Lines in the misses](rx-evidence/human-lines-2026-12-02.md) tallied five judgings (revs. 18a–20)
by the route of each cause:
- decisive causes in the digest: explained 92 of 100;
- decisive causes that need a requested line: explained 3 of 14.

Two moments miss in all five judgings: 23.Rxe5 (185264271324) and 15...Nxf2 (185371835722). The
second is the mid-term's demonstration moment.

## 4. The week-1 criteria against the evidence

| Criterion (week 1) | Target | Evidence at the close |
| --- | --- | --- |
| Tactical cause detection | 90% | M2b **0.87** on the eight games (rev. 20): 92 of 100 for causes in the digest, 3 of 14 for causes that need a requested line. Not reached overall, but near it where the cause is in the digest. |
| Critical reply detection | 90% | Not measured separately. The digest serves the engine's reply and best lines (`board`'s same reply, `compare_lines`). |
| Explanation reliability (checkable claims confirmed) | 95% | **94.9%** of sentences not judged wrong or `search_only` (rev. 20: M1b + M1s = 5.14 per 100); 95.4% by M1b alone. Judged by a model, not proven by code. |
| Candidate-move interaction | 95% | Tools exist: `judge_move`, `explore`, `compare_lines`. Not measured as a rate. |
| User understanding | 4/5 | Judge score **4.33/5**, but from a model judge, not from users. No pilot with users was run. |

## 5. Limits

- **The eight games were measured through twenty revisions.** The current numbers may fit those
  games. Test was opened once (LT) and Test 2 was postponed. The corpus set (eight amateur games,
  `tools/rx/corpus.py`) is ready for a measurement on new games, but its references have no
  reviewed key causes yet.
- **The judge is a model** (`claude-opus-5-5`, judge v2, audited). No human rated the
  commentaries, and the user-understanding criterion is untested.
- **Judge v1 and judge v2 differ.** RX2's baseline (judge v1) and the rev. 18–20 rows (judge v2)
  are compared as a direction only, not as a measured gain.
- **Causes that need a requested line** are where the decisive causes are missed (§3.3). The lines
  are already served. The miss is in which line the writer takes as the cause.
- **Not covered:**
  - a master's refuted tempting move (the human corpus: 17% of alternatives, outside the engine's
    first five in about half the cases);
  - English commentary from the agent (the guides are Korean; the code renderer is English);
  - BRILLIANT beyond the provisional `brilliant_p2`.

## 6. State at the close

- **Code:** `src/calliope/{facts,reasoning,results,server,agent}`, `tools/` and `viewer/`. See
  [`README.md`](../../README.md). The package boundaries are enforced by
  `tests/test_package_boundaries.py`.
- **Defaults:**
  - harness rev. 20 (`harness_v8`, `harness_guide_v4`);
  - `claude-haiku-5-5` at `effort="medium"` on the Claude API;
  - the guard's bound on (`CALLIOPE_GUARD_BOUND=0` counts every request);
  - the analysis prefetch on a second engine on.
- **Environment:** the server runs on Windows and in WSL. The RX runner and the test runs have
  used WSL so far.
- **Tags:**
  - `legacy-final` and `legacy-mvp-g0` hold the MVP;
  - `agent-tools-v7`, `agent-tools-v9` and `agent-tools-v10` hold the tool versions the RX arms ran
    against. The harness freeze is `rx-evidence/lt/freeze-v1.json`;
  - `abandoned/*` and `archive/*` hold the directions not taken and the archived states.

## 7. Open work, if time remains

In order of what it would add to this record:

1. **Rev. 20 on new games** (the corpus set). Write and review the eight games' key causes
   (`python -m tools.rx.corpus hints` gives the human comments as leads), run rev. 20, and judge
   it. This is the check against fitting the eight games.
2. **A second eight-game pass of rev. 20.** Every earlier revision has two. One pass leaves the
   spread unknown.
3. **Causes that need a requested line.** Make the writer take the line that `compare_lines`
   already serves as the cause at the two always-missed moments. This is a harness change with a
   score row.
4. **A small user pilot** for the week-1 understanding criterion: engine analysis alone against
   Calliope's commentary, 1–5.
5. **The refuted tempting move.** This is a new direction and would need a design document first.
