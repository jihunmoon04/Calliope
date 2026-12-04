# A plain LLM against Calliope on the same moments (2026-12-04)

**Question** (the midterm review): how does a plain LLM's commentary compare with Calliope's
fact-checked commentary, scored on the same metric?

**Answer.** All three arms used the same model and were judged under one protocol on the 24 fixed
moments of score row `m8-rev20-claude`. Calliope rev. 20 wrote 9 wrong sentences per 100. The same
model with no tools wrote 49 per 100. Given the stored engine numbers, it wrote 33 per 100.
Calliope explained the decisive cause at 87% of moments, against 17% and 26%.

## 1. Arms

All three arms used `claude-haiku-5-5` at effort `medium`, the model and setting of rev. 20's
row. The comparison therefore isolates the harness, the tools and the checks.

| Arm | What the model got | Tools, checks |
| --- | --- | --- |
| **B0**, LLM only | The game's moves up to and including the move (PGN movetext), the move and which side played it | none |
| **B1**, LLM + engine numbers | B0, plus what a review tool shows, taken from the moment's stored analysis (the reference's digest, no new engine runs): the grade (and label), the evaluation before the move (the best move's), after the move, the engine's best move and its line | none |
| **C**, Calliope rev. 20 | The rev. 20 commentaries already written for these moments (runs in `m8-rev20-claude`), unchanged | harness v8, tools, frame checks |

**The prompt (B0 and B1, Korean).** The system message reads: "You are a chess commentator; for a
general chess-playing reader, comment on one scene of a game in Korean (합니다체), as a human
commentator would." The user message holds the movetext, the move and side, B1's engine block,
and the task: "Explain in 5–9 sentences why this move was good or bad and what the decisive cause
of this scene was. State the decisive cause first, and use concrete pieces, squares and lines."
The answer was asked one sentence per line, with no numbering or heading, so that each line is a
judged sentence, as Calliope's submitted sentences are. The exact text is in
`baseline/generate.py`.

The moments were the same as the row's: hung 14/25/68, rapid 40/52/54, fresh 56/62/76, fourth
37/38/56, 184800218248 12/57/58, 185264271324 29/45/67, 185371835722 30/31/32, 185922072242
138/139/140.

## 2. Judging: one protocol for all three arms

Judge v2 shows each sentence's cited evidence. B0 and B1 cite nothing, so all three arms were
re-judged under **judge_v2_nocite** (`baseline/judge_v2_nocite.md`). It is judge v2 with these
changes:

- No sentence carries evidence or a class (`sourced` or `interpretation`).
- The reference and its boards are the only evidence. The judge checks the positions before and
  after the move, and along the reference's lines, with python-chess.
- A line beyond the reference's is `ok` only when the sentence presents it as a search or as its
  own line, the line is legal and its board facts check out.
- `source` means a number given as the analysis's (unsourced or named so) that the reference
  contradicts.
- A sentence that only gives a reading is judged on the facts it states.

The verdicts, the wrong kinds, the key-cause rule and the 1–5 score are judge v2's. M1b, M1s, M2b
and score are computed by `tools.rx.score.rates` and `tools.rx.report.moment_values`, the code
of the score row.

- **Blind.** There was one part per game, holding its 3 moments × 3 arms: 9 items, shuffled,
  with random 8-hex keys and no arm labels. The key map was kept outside the parts. The judge
  was told that several writers with different inputs commented each moment, and that it must
  never judge one commentary by another.
- **Judge.** Eight headless Claude Code sessions (`claude -p`, `claude-opus-5-5`, the owner's
  subscription; `apiKeySource: none`) were run, one in each part's directory, as before.
- **Checks.** All eight `judging.json` files validate against the schema and judge every
  sentence. A transcript audit found no path or command outside each part's directory.

## 3. Results (24 moments; M2b over the 23 that have a decisive key cause)

| Arm | M1b wrong / 100 | M1s / 100 | doubtful / 100 | M2b decisive explained | Score 1–5 | Sentences | Wrong sentences |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B0, LLM only | **49.1** (39.4 – 59.3) | 1.7 | 2.3 | **0.17** (0.05 – 0.30) | **1.75** | 175 | 86 |
| B1, LLM + engine numbers | **32.7** (26.2 – 39.6) | 0.0 | 0.6 | **0.26** (0.12 – 0.42) | **2.62** | 171 | 56 |
| C, Calliope rev. 20, re-judged | **9.1** (5.7 – 12.9) | 0.0 | 0.6 | **0.87** (0.74 – 0.96) | **4.25** | 175 | 16 |
| C, rev. 20 as scored (judge v2 with evidence) | 4.57 | 0.57 | 0 | 0.87 | 4.33 | 175 | 8 |

The ranges are 90% bootstrap intervals over moments. The paired differences were:

| Paired difference | M1b | M2b | Score |
| --- | --- | --- | --- |
| C − B0 | −40.0 (−50.0 … −30.2) | +0.70 (+0.54 … +0.85) | +2.50 (+2.08 … +2.92) |
| C − B1 | −23.6 (−30.8 … −16.6) | +0.61 (+0.43 … +0.78) | +1.62 (+1.29 … +1.96) |

By moment, C had fewer wrong sentences than B0 at 21 of 24 moments (2 equal, 1 more). It had fewer
than B1 at 18 (5 equal, 1 more).

**The wrong kinds:**

| Arm | `cause_not_in_lines` | `piece_or_side` | `grade` | `other` | `source` | `unplayable_line` | `old_attack_as_new` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B0 | 37 | 18 | 14 | 15 | 1 | 1 | 0 |
| B1 | 24 | 12 | 1 | 12 | 4 | 2 | 1 |
| C | 0 | 1 | 0 | 8 | 5 | 0 | 2 |

Most of B0's errors are invented tactics and misread boards: pieces on squares where none
stand, pawns in a pawnless ending, a mate-allowing move called "the strongest reply". B1 gets the
grade right once it is told, but still invents the cause.

**The protocol moved Calliope's own numbers.** Without evidence, Calliope rose from 8 wrong
sentences to 16 (4.57 → 9.14 a 100), and from 1 `search_only` to 0. Most of the new ones are
`source` or `other`:

- a line the agent extended past the reference's end, which judge v2 had accepted from its cited
  `agent` or `search` evidence;
- a material change worded as the standing (`형세`).

M2b was unchanged (0.87) and the score moved by −0.08. The C-versus-baseline comparison is
therefore made on the protocol that is stricter for Calliope.

## 4. Example: rapid ply 54, 27...Nxf7?? (28.Rxe8#)

- **B0**, sentence 8, `wrong` (`grade`): "따라서 27...Nxf7은 이 장면을 사실상 끝내는, 가장 강력하고
  정확한 응수입니다." The judge: the reference grades it a mistake that allows mate in one. B0's
  sentence 1 ("결정적 원인은 27...Nxf7이 나이트 포크가 된다는 점입니다.") is also wrong
  (`cause_not_in_lines`). The commentary scored 1, with the decisive cause `not` explained.
- **B1**, sentence 4, `wrong` (`cause_not_in_lines`): "반면 27...Nxf7은 흑 킹의 도주로를 나이트가
  스스로 막는 수이며, 이 나이트 되잡기 때문에 백의 기물 조합이 완성되어 버립니다." The judge: the
  cause is that the d6 knight stops defending e8 (28.Rxe8#), not a blocked flight square. The
  commentary scored 2, with the decisive cause `partly` explained.
- **C**, sentence 2, `ok`: "이 수로 나이트 d6이 자리를 비워 가면서, 흑 룩 e8을 지키던 유일한
  수비가 사라졌습니다." Sentence 3, `ok`, adds "그 빈자리를 백 룩 e5가 파고들어 28.Rxe8#이
  됩니다." The commentary scored 4, with the decisive cause `explained`. Two of its eight sentences
  were judged wrong under this protocol: a material frame, and a 27...Kxf7 line extended past the
  reference.

## 5. Cost

B0 and B1 made 48 Claude API calls: 34,768 input and 231,907 output tokens (thinking included),
**$0.119** by `tools.rx.claude.cost`. The first, single-process attempt was stopped after 4 calls
and resumed in four shards. Its one interrupted request is not in the usage records; it cost at
most about $0.008. The estimate before running was ≤ $0.39 at worst (16k output tokens a call)
and about $0.05–0.10 expected. Judging ran on the subscription (usage, not cost). C needed no new
run.

## 6. Caveats

- **24 moments, one run per arm, one judge model.** These are the same 24 moments as the row, all
  key moments (mistakes, blunders, brilliant and best moves). No second judge or second sample was
  run.
- **Blinding is imperfect.** Calliope's style ("판정은 실수", "엔진 1순위", "기대 점수") and B1's
  engine numbers are recognisable. The judge was told to judge each item alone against the
  reference.
- **Judging against Calliope's own analysis record.** The reference is Calliope's analysis, and
  its key causes were reviewed by the owner. Calliope's sentences paraphrase the same record, so
  they are easier to verify. B0 and B1 claims that the record neither shows nor contradicts
  count as `cause_not_in_lines` when they state a concrete cause or consequence, or as `doubtful`.
  Part of B0's and B1's wrong count is "not in the record" rather than "refuted on the board".
  Many are both, since the judge checked the boards with python-chess.
- **B1's input wording.** B1 was told "수 전 평가 (엔진 최선수 기준)", the best move's score. Two
  B1 sentences restating it as "the evaluation before the move" were judged `source` (rapid-54,
  fresh-76). Without them B1's M1b would be 31.6.
- **Sentence units differ slightly.** Calliope's submitted sentences sometimes hold two Korean
  sentences. B0 and B1 wrote one per line. The rate per commentary is also given (wrong per
  moment: B0 3.58, B1 2.33, C 0.67).
- **No scorecard row.** `python -m tools.rx score` builds a row from RX runs and their audited
  judging exports. It has no notion of tool-free arms or of this protocol, so no row was added.

## 7. Files

- **In git** (`baseline/`, run from a working copy outside the repository):
  - `extract.py` collects the 24 moments, the rev. 20 sentences and the references from judging
    `97ef7175`;
  - `generate.py` writes B0 and B1;
  - `judge_bundle.py` builds the blind parts and the key;
  - `judge_v2_nocite.md` is the judge prompt;
  - `run_judge.ps1` runs the judge sessions;
  - `validate.py` and `audit.py` check the judgings and the transcripts;
  - `tally.py` gives the rates;
  - `paired.py` gives the pairs and intervals.
- **Outside git** (WSL `~/.local/share/calliope/rx/baseline/`):
  - `generations*.json` (prompts, texts, usage);
  - `judging_key.json`;
  - `judging/partNN/` (bundles, references, judgings);
  - `sessions/` (stream logs; parts 1–4 were decoded with the console codepage, so their Korean
    is garbled, but paths and commands are intact);
  - `results.json`, `audit.json`;
  - `all.txt` (every verdict with its sentence).
