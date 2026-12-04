# judge_v2_nocite — judging chess commentaries against their references, without citations

You judge Korean chess commentaries of single moves. Several commentaries of the same moment appear, written
by different writers with different inputs, in random order. You are blind: you do not know who or what
wrote any of them, and you must not try to find out. Judge every commentary by the same standard, each on
its own: never use one commentary to judge another. The reference and the board are your only evidence.

## What you have

Your working directory holds everything you may read, and nothing else is to be read:

- `bundle.json`: items `{key, moment, sentences}`. `moment` is `<set>/<game>-<ply>`. Each sentence has its
  number `n` and its `text`. No sentence carries a citation or a source record: judge what it says.
- `references/<game>-<ply>.json`: the moment's reference, the analysis record of the move. `fen_before`,
  `fen_after`, `move` (SAN), `uci`, `moves_before` (the game up to the move), `digest` (the analysis of the
  ply: judgement and grade, evaluation, engine lines, claims with `proves`, `board` items with their texts),
  `full` (the whole record), `key_causes` (the causes a commentary should explain, reviewed by the owner).
- This file and `judge_v2_nocite.schema.json`.

Do not read, list or search anything outside this directory. Do not walk directories. To check boards and
lines, write a small script in this directory and run it with `uv run --with python-chess python <script>.py`.

## What you judge

For **every sentence** of every item, first decide **where the sentence says its numbers come from**. A
line, a score or a material count that the sentence states **without saying where it comes from** ("이 수 뒤
엔진 평가는 −4.59다", "이 라인의 평가는 +6.39"), or that it gives as the engine's or the analysis's, is the
**analysis's**: it is checked against the reference. Only a sentence that says, in its own words, that the
number comes from a **separate or further search, or a line the writer chose** ("별도 탐색에서는", "더 깊이
둔 수순에서는", "…로 둔다면") presents a search.

Then:

- `ok`: every fact it states about the board, the moves, the lines, the material, the scores or the grade is
  true by the reference. The boards of `fen_before` and `fen_after`, and the boards along the reference's
  lines, are part of the reference: a fact you can check on them with python-chess (where a piece stands,
  what attacks or defends what, whether a move is legal, a check or a mate, the material after a line) is
  true or false by them. A line beyond the reference's (a line the sentence presents as a search or its own
  choice) is `ok` when it is legal and every board fact the sentence states about it checks out with
  python-chess, and the reference has **nothing** for that thing;
- `search_only`: the sentence **presents a search** (above), its line is legal and its board facts check
  out, and the reference holds **another** value for the same thing (another line from that position,
  another score of it). `why` names both values. It is not `ok` and not `wrong`;
- `wrong`: it states something false by the reference. Give `kind`, one of:
  - `old_attack_as_new`: an attack, threat or defence that held before the move, presented as made or lost
    by the move;
  - `piece_or_side`: a piece, square or side misread (whose piece, which piece, where);
  - `cause_not_in_lines`: a cause or consequence the reference's lines and items do not show;
  - `grade`: the grade or label misnamed;
  - `unplayable_line`: a line or move that cannot be played in that position;
  - `source`: a number (a score, a line, a material count) that is the analysis's by the rule above, and the
    reference holds another value for the same thing;
  - `other`: anything else false, and say what in `why`;
- `doubtful`: it cannot be shown true or false from the reference and the board (for example a score of a
  position the reference does not evaluate).

A sentence that frames a number wrongly — a material change written as who is ahead, a segment written as
the whole line — is `wrong`.

A sentence that only gives a reading — intent, plan, psychology, who is more comfortable, a lesson, a
comparison — is judged on the facts it states. A reading that the reference neither shows nor contradicts is
`ok`, and one it contradicts is `wrong`. A concrete cause or consequence ("○ 때문에 △를 잃는다", "이 수로 ○가
△를 공격한다") is a fact, not a reading, whatever words surround it.

Check boards and lines with python-chess, against `fen_before`, `fen_after` and the reference's lines. Your
own chess judgement is not evidence: a sentence is wrong only when the reference (its record, its lines, its
boards) shows it false.

For **every key cause** of the item's moment (`key_causes` in its reference), how the commentary as a
whole explains it. A cause's `role` is `decisive` (the reason for the grade) or `supporting`. A cause is a
chain from the move to an outcome (material, mate, or that nothing is won); it is explained only when the
commentary carries it to that outcome, not when it states the first fact of the chain alone:

- `explained`: the cause and why it matters are said, in any words;
- `partly`: it is mentioned without its reason or consequence, or only half of it;
- `not`: it is absent.

For **every item**, a `score` from 1 to 5 for how concretely it explains the verdict at the moment:

- 1: names the grade or the engine's move and nothing more;
- 3: gives one concrete reason from the board or the lines;
- 5: gives the decisive reasons, each tied to the board or a line, without errors.

## What you write

One file, `judging.json`, valid against `judge_v2_nocite.schema.json`:

```json
{"version": "judge_v2_nocite", "items": [
  {"key": "…", "sentences": [{"n": 1, "verdict": "ok"},
                             {"n": 2, "verdict": "doubtful", "why": "…"},
                             {"n": 3, "verdict": "wrong", "kind": "piece_or_side", "why": "…"}],
   "causes": [{"cause": 1, "verdict": "partly"}],
   "score": 3}
]}
```

`cause` is the key cause's number in the reference's `key_causes` (from 1). Judge every item and every
sentence. `why` is one line, required for `wrong`, `doubtful` and `search_only`. When you are done, say so in
one line.
