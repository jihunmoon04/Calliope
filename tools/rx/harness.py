"""HS-D: arm H of the RX runner — per fixed moment, the facts and the decisive cause in one turn, a
judge that never sees the key causes, at most two retries, then the submit step behind a gate.

LT-D §5 (rev. 5, the default): the facts reply ends with a block of typed claims; code checks each
claim's value and source against the record its handle serves (H2, never the prose); the judge reads
the checked claims and their records (rubric v3, H3); at submission a model request reads the final
sentences against the checked claims and holds a contradicting or unbacked one (H5). Rev. 4 (HS rev.
4, `harness_v2`) stays reachable for its runs (`RunSpec.harness_revision`).

The stages drive `run._loop` (the plain loop) with the runner's messages from `harness_v1.md`; the
judge is one request on the run's model with `harness_judge_v1.md`. The gate (`(phase, current_ply)`,
review B2) sends `submit_commentary` to the server only at the current moment's submit step and only
when every subject of the call is that moment; anything else is answered by the runner and logged as
`tool_unsent` with `reason: "harness_gate"`.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

import anyio
import chess.pgn

from .turns import Ordered, TurnLock, held

PROMPTS = Path(__file__).resolve().parent / "prompts"
REVISION = 8  # AF-D §4: rev. 7's stages with the code frame check in place of the sentence check
# revision → (messages, judge rubric, sentence check)
VERSIONS = {
    4: ("harness_v2", "harness_judge_v1", None),
    5: ("harness_v3", "harness_judge_v2", "harness_sentences_v1"),
    6: ("harness_v3", "harness_judge_v2", "harness_sentences_v2"),  # scores by side, not digits
    7: ("harness_v3", "harness_judge_v3", "harness_sentences_v2"),  # the judge reads scores so too
    8: ("harness_v4", "harness_judge_v3", None),  # AF-D §4: the frame check, no model check
    9: ("harness_v5", "harness_judge_v3", None),  # TB-D §3: a conversation per moment, the guard
    10: ("harness_v5", "harness_judge_v3", None),  # rev. 9 with the frame check v2 (change log)
    11: ("harness_v5", "harness_judge_v3", None),  # rev. 10 with the frame check v3 (change log)
    12: ("harness_v6", "harness_judge_v3", None),  # WG-D: rev. 11 and tier 1's batches, tier 0
    13: ("harness_v6", "harness_judge_v3", None),  # rev. 12, tier 1 cheaper (the change log)
    14: ("harness_v6", "harness_judge_v3", None),  # rev. 13, short handles resolved (change log)
    15: ("harness_v6", "harness_judge_v3", None),  # rev. 14, tier-1 cites completed (change log)
    16: ("harness_v6", "harness_judge_v3", None),  # rev. 15 with RV-1's harness corrections
    17: ("harness_v6", "harness_judge_v3", None),  # rev. 16, tier 2's rewrites (change log)
    18: ("harness_v6", "harness_judge_v3", None),  # rev. 17, the survey's kinds (change log)
    19: ("harness_v7", "harness_judge_v3", None),  # rev. 18, a writing turn of its own (change log)
    20: ("harness_v8", "harness_judge_v3", None),  # rev. 20, atomic codes & lightweight submit
    21: ("harness_v8", "harness_judge_v3", None),  # rev. 20 with harness_guide_v5 (change log)
    22: ("harness_v8", "harness_judge_v3", None),  # rev. 21, faster: concurrent facts (change log)
    23: ("harness_v8", "harness_judge_v3", None),  # rev. 22, guide v6 and no tier-2 overview
    24: ("harness_v9", "harness_judge_v3", None),  # rev. 23, sentences marked fact or inference
}
# AF-D §4.4: the frame check (code); v2 holds a change written with "물질 차이"/"물질은" too;
# v3 reads the cited line's ledger, crossovers, "no change" and ledger terms
# v4 (rev. 12): v3 without the false holds the review of 2026-11-10 found
FRAMES = {8: "harness_frames_v1", 9: "harness_frames_v1", 10: "harness_frames_v2",
          11: "harness_frames_v3", 12: "harness_frames_v4",
          13: "harness_frames_v4", 14: "harness_frames_v4", 15: "harness_frames_v4",
          16: "harness_frames_v5", 17: "harness_frames_v5", 18: "harness_frames_v6",
          19: "harness_frames_v6", 20: "harness_frames_v7",
          21: "harness_frames_v7", 22: "harness_frames_v7",
          23: "harness_frames_v7", 24: "harness_frames_v7"}  # fmt: skip
# TB-D B1: the revisions with a conversation per moment and the guard
PER_MOMENT = (9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24)
# TB-D B2: the tools a rev. 9 harness serves, and its system message
HARNESS_TOOLS = ("ply", "judge_move", "detail", "facts", "explore", "compare_lines", "squares",
                 "game_overview", "submit_commentary", "definitions")  # fmt: skip
TIERED = (12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24)  # WG-D: the revisions that comment the whole game in three tiers
TIER1_GUIDE = "harness_tier1_v1"  # WG-D §2.1: tier 1's system message (rev. 12)
TIER1_GUIDES = {12: TIER1_GUIDE, 13: "harness_tier1_v2", 14: "harness_tier1_v2",
                15: "harness_tier1_v3", 16: "harness_tier1_v3", 17: "harness_tier1_v3",
                18: "harness_tier1_v4", 19: "harness_tier1_v4", 20: "harness_tier1_v5",
                21: "harness_tier1_v5", 22: "harness_tier1_v5",
                23: "harness_tier1_v5", 24: "harness_tier1_v6"}  # v2: no handle in a sentence's text; v3: what a number cites  # fmt: skip
# rev. 13 (the change log, "tier 1 cheaper"): handles written into a tier-1 sentence's text are
# taken out before the call is sent, and a batch ends once every ply of it is accepted
LEAN_TIER1 = (13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24)
# rev. 14: a tier-1 cite written by its short name ("j7" for "j7.<24 hex>") is the handle of that
# name in its ply's digest, when the digest has exactly one
SHORT_HANDLES = (14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24)
# rev. 15: a tier-1 sentence that writes a score or a rank ("1순위") its ply's digest gives under a
# handle the sentence does not cite has that handle added to its `cites`
COMPLETE_CITES = (15, 16, 17, 18, 19, 20, 21, 22, 23, 24)
# rev. 16 (RV-1, docs/design/review-2026-11-11.md): tier 1's story holds every accepted ply (P5-2),
# tier 1 refuses tools it does not offer (P5-5), its rewrites read normalized arguments (P5-9) and
# keep a bracketed square (P5-10), and tier 0 needs the line to start at the commented ply or the
# next (P5-4); the frame check is v5 (P5-1, P5-6, P5-7, P5-8)
REVIEWED = (16, 17, 18, 19, 20, 21, 22, 23, 24)
# rev. 17 (the eight-game survey): tier 2's submissions get tier 1's rewrites. A missing `agent`
# is the commentator; a short cite is resolved from the handles the moment's answers wrote; a
# comparison (`k`) or fact (`f`) handle cited alone is dropped; handles named in a sentence's text
# are taken out; a score or rank a `ply` answer gives is cited by its handle
TIER2_LEAN = (17, 18, 19, 20, 21, 22, 23, 24)
# rev. 19 (rev19-wrong-sentence-causes.md): a tier-2 moment is written in a conversation of its own
# that holds the facts answer and the checked claims as code writes them, not the tool answers;
# the writer has `WRITER_TOOLS` only. The server allows a material proposition's standings (S3)
WRITER = (19, 20, 21, 22, 23, 24)
WRITER_TOOLS = ("detail", "submit_commentary")
STANDING_NUMBERS = (19, 20, 21, 22, 23, 24)
# rev. 20: code-only citation handles (atomic `b`/`m`) and minimal `submit_commentary` schema
CODES_ONLY = (20, 21, 22, 23, 24)
# rev. 22 (change log 2026-12-05): the same commentary, sooner. Tier 2's moments gather and check
# their facts concurrently (at most `CONCURRENT_MOMENTS` at once), without the story; their writers
# then run one at a time in the moments' order, each told the moments written before it. A tier-2
# writer ends once its submission is accepted (no closing answer), and tier 1's `ply` digests are
# fetched while tier 2 runs
CONCURRENT = (22, 23, 24)
CONCURRENT_MOMENTS = 3
# rev. 23 (change log 2026-12-05): `harness_guide_v6` names `facts`' families (v5 listed the kinds
# of its citable items, and 4 of rev. 22's 14 `facts` calls asked for "exposed" or "pawn"), and
# tier 2 is not offered `game_overview` (the moment's `ply` and lines are what it needs; one call
# in rev. 22's runs waited 69.7 s for the game's summaries)
NO_OVERVIEW = (23, 24)
# rev. 24 (change log 2026-12-05): rev. 23 with each sourced sentence marked `fact` (one source's
# fact) or `inference` (cited facts tied into a cause), the deciding inference first — guide v7,
# tier 1 v6, messages v9 and a `kind` in the codes-only submit schema. The viewer shows inferences
# and interpretations first and folds the facts
KINDS = (24,)
TIER2_DROPPED = ("k", "f")  # handles the server refuses as a citation by themselves
TIER1_TOOLS = ("detail", "submit_commentary")  # WG-D §2: no explore, facts or ply
TIER1_FIRST = 60_000  # WG-D §2: a batch's first message, counted tokens at most
TIER1_TURNS = 6  # WG-D §2: a batch's turns at most
TIER1_ASKS = 2  # re-asks when a batch ends with nothing accepted
HARNESS_GUIDE = "harness_guide_v1"  # TB-D B2: v2 (9,019 tokens) had twice v1's wrong sentences
# rev. 18: v3 is v1 with the eight-game survey's rules (exclusive words, material against a cited
# comparison, a line's end, ranks, check direction, defences and pins)
# rev. 21 (change log 2026-12-04): v5 is v4 with guide v9's additions — citing per sentence, a
# refusal met by citing first, the opening without uncited moves — and S3's ranks, counts, mates
GUIDES = {18: "harness_guide_v3", 19: "harness_guide_v3", 20: "harness_guide_v4",
          21: "harness_guide_v5", 22: "harness_guide_v5", 23: "harness_guide_v6", 24: "harness_guide_v7"}


def guide_of(rev: int, given: str | None = None) -> str:
    """The tier-2 guide a revision's run is given: the flag's, else the revision's, else v1."""

    return given or GUIDES.get(rev, HARNESS_GUIDE)
ANSWER_CAP = 24_576  # TB-D B3: a tool message's `content`, UTF-8 bytes
MOMENT_ENDS = (
    "moment_budget",
    "moment_cut",
    "moment_refused",
)  # TB-D B7: the moment ends, not the run
# the sentence-check verdicts that hold a submission, by revision (A12: from 7, contradictions only;
# `unbacked` sentences are recorded, not held)
HOLD_ON = {5: ("contradicts", "unbacked"), 6: ("contradicts", "unbacked"), 7: ("contradicts",)}
HARNESS_VERSION, JUDGE_VERSION, SENTENCES_VERSION = VERSIONS[REVISION]
RETRIES = 2
SUBMIT_ASKS = 3  # HS rev. 4 (A2): re-asks when a submit step ends with its moment not accepted
HOLDS = 2  # LT-D §5.5: holds of the sentence check a moment; the next call goes unchecked
JUDGE_RECORDS = 2500  # LT-D §5.3: characters of the cited records' summaries the judge reads
CLAIM_KINDS = ("line_net", "line_capture", "piece_at_end", "defenders", "attackers",
               "better_for_mover", "score")  # fmt: skip


def messages_of(path: Path = PROMPTS / f"{HARNESS_VERSION}.md") -> dict[str, str]:
    """The `## name` sections of `harness_v1.md`, each its text."""

    out, name, lines = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if name:
                out[name] = "\n".join(lines).strip()
            name, lines = line[3:].strip(), []
        elif name:
            lines.append(line)
    if name:
        out[name] = "\n".join(lines).strip()
    return out


def _system(name: str | None) -> str | None:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip() if name else None


ALL_MESSAGES = {rev: messages_of(PROMPTS / f"{v[0]}.md") for rev, v in VERSIONS.items()}
JUDGES = {rev: _system(v[1]) for rev, v in VERSIONS.items()}
SENTENCE_SYSTEMS = {rev: _system(v[2]) for rev, v in VERSIONS.items()}
MESSAGES = ALL_MESSAGES[REVISION]
JUDGE_SYSTEM = JUDGES[REVISION]


def revision_of(spec) -> int:
    """The harness revision a run uses: `RunSpec.harness_revision`, rev. 5 by default."""

    rev = getattr(spec, "harness_revision", REVISION)
    if rev not in VERSIONS:
        raise ValueError(f"no harness revision {rev}; revisions: {sorted(VERSIONS)}")
    return rev


class Game:
    """The game's moves, for the gate's check of a subject named by position and move."""

    def __init__(self, pgn: str) -> None:
        game = chess.pgn.read_game(io.StringIO(pgn))
        board = game.board()
        self.start_fen = board.fen()
        self.uci, self.san = [], []
        for move in game.mainline_moves():
            self.uci.append(move.uci())
            self.san.append(board.san(move))
            board.push(move)

    def before(self, ply: int) -> list[str]:
        return self.uci[: ply - 1]


def _position_path(position, game: Game) -> list[str] | None:
    if not isinstance(position, dict):
        return None
    if isinstance(position.get("from_root"), list):
        return [str(m) for m in position["from_root"]]
    ply, at = position.get("ply"), position.get("at", "after")
    if isinstance(ply, int) and not isinstance(ply, bool):
        return game.uci[: ply if at == "after" else ply - 1]
    return None


def subject_ply(subject, game: Game) -> int | None:
    """The game ply a subject of `submit_commentary` names, or None (a variation, a malformed
    subject). By `ply`, or by `position` and `move` when the position is the one before a played
    move and the move is that move (in UCI or SAN)."""

    if not isinstance(subject, dict):
        return None
    ply = subject.get("ply")
    if ply is not None:
        return ply if isinstance(ply, int) and not isinstance(ply, bool) else None
    path, move = _position_path(subject.get("position"), game), subject.get("move")
    if path is None or not isinstance(move, str):
        return None
    candidate = len(path) + 1
    if candidate > len(game.uci) or path != game.before(candidate):
        return None
    return candidate if move in (game.uci[candidate - 1], game.san[candidate - 1]) else None


def _json(value):
    """A JSON string read as its value, as the MCP server reads an argument given as a string for a
    list or an object (`pre_parse_json`, HS rev. 4 A3); anything else as it is."""

    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def normalized(arguments: dict) -> dict:
    """A `submit_commentary` call's arguments with `items`, `position` and each item's `position`
    read as the server reads them (A3)."""

    out = dict(arguments)
    for key in ("items", "position"):
        if key in out:
            out[key] = _json(out[key])
    if isinstance(out.get("items"), list):
        out["items"] = [
            (
                {**i, "position": _json(i["position"])}
                if isinstance(i, dict) and "position" in i
                else i
            )
            for i in out["items"]
        ]
    return out


def accepted(text: str) -> bool:
    """Whether a `submit_commentary` answer accepted its subject, or one of its items (the gate let
    only the current moment through): `accepted`, or an item `accepted` or `duplicate`."""

    try:
        answer = json.loads(text)
    except ValueError:
        return False
    if not isinstance(answer, dict):
        return False
    if isinstance(answer.get("items"), list):
        return any(
            isinstance(o, dict) and o.get("outcome") in ("accepted", "duplicate")
            for o in answer["items"]
        )
    return answer.get("accepted") is True


def accepted_subjects(arguments: dict, text: str, game: Game,
                      current: int | None) -> list[tuple[int, list[str], list[str]]]:  # fmt: skip
    """WG-D §2: each subject a `submit_commentary` answer accepted (or found a duplicate of), as
    (its ply, its sentences, the handles they cite); a call without `items` is the current ply's."""

    try:
        answer = json.loads(text)
    except ValueError:
        return []
    if not isinstance(answer, dict):
        return []

    def parts(subject) -> tuple[list[str], list[str]]:
        sentences = [s for s in (subject or {}).get("sentences") or [] if isinstance(s, dict)]
        texts = [s["text"] for s in sentences if isinstance(s.get("text"), str) and s["text"]]
        cites = [c for s in sentences for c in s.get("cites") or [] if isinstance(c, str)]
        return texts, list(dict.fromkeys(cites))

    if isinstance(answer.get("items"), list):
        items = arguments.get("items") if isinstance(arguments.get("items"), list) else []
        out = []
        for position, outcome in enumerate(answer["items"]):
            if not isinstance(outcome, dict) or outcome.get("outcome") not in ("accepted", "duplicate"):
                continue
            index = outcome.get("index", position)
            subject = items[index] if isinstance(index, int) and 0 <= index < len(items) else None
            ply = subject_ply(subject, game) if isinstance(subject, dict) else None
            if ply is not None:
                out.append((ply, *parts(subject)))
        return out
    if answer.get("accepted") is True:
        ply = current if current is not None else subject_ply(arguments, game)
        return [(ply, *parts(arguments))] if ply is not None else []
    return []


HANDLE_NOTE = re.compile(r"\s*[(\[]\s*([A-Za-z][\w.:-]*(?:\s*[,/·]\s*[A-Za-z][\w.:-]*)*)\s*[)\]]")


def strip_cited_handles(arguments: dict, keep_squares: bool = False) -> tuple[dict, int]:
    """Rev. 13: a bracket in a sentence's text that holds only handles the sentence cites ("(j11)",
    "(c47, s111)", the full ref or its short name) is taken out; anything else stays. The
    arguments as sent, and how many brackets went."""

    out = json.loads(json.dumps(arguments))
    removed = 0
    subjects = out["items"] if isinstance(out.get("items"), list) else [out]
    for subject in subjects:
        if not isinstance(subject, dict):
            continue
        for sentence in subject.get("sentences") or []:
            if not isinstance(sentence, dict) or not isinstance(sentence.get("text"), str):
                continue
            cites = [c for c in sentence.get("cites") or [] if isinstance(c, str)]
            names = set(cites) | {c.split(".", 1)[0] for c in cites} | {c.split(":", 1)[0] for c in cites}

            def drop(match, names=names):
                nonlocal removed
                tokens = [t.strip() for t in re.split(r"[,/·]", match.group(1))]
                if keep_squares and any(re.fullmatch(r"[a-h][1-8]", t) for t in tokens):
                    return match.group(0)  # RV-1 P5-10: "(c4)" is a square, whatever cites c4
                if tokens and all(t in names for t in tokens):
                    removed += 1
                    return ""
                return match.group(0)

            sentence["text"] = HANDLE_NOTE.sub(drop, sentence["text"])
    return out, removed


def short_names(text: str) -> dict[str, str]:
    """Rev. 14: each handle an answer writes, by its short name ("j7"); a name two handles share
    is left out."""

    from calliope.agent.record import HANDLE

    seen: dict[str, set[str]] = {}
    for ref in HANDLE.findall(text or ""):
        seen.setdefault(ref.split(".", 1)[0], set()).add(ref)
    return {name: next(iter(refs)) for name, refs in seen.items() if len(refs) == 1}


def resolve_short_handles(arguments: dict, refs: dict[int, dict[str, str]],
                          game: Game) -> tuple[dict, int]:  # fmt: skip
    """Rev. 14: each subject's `cites` and `states` written by a short name its ply's digest has,
    as the full handle. The arguments as sent, and how many were resolved."""

    out = json.loads(json.dumps(arguments))
    resolved = 0
    subjects = out["items"] if isinstance(out.get("items"), list) else [out]
    for subject in subjects:
        if not isinstance(subject, dict):
            continue
        ply = subject_ply(subject, game)
        names = refs.get(ply) or {}
        ids = {p.get("id") for p in subject.get("propositions") or [] if isinstance(p, dict)}
        for sentence in subject.get("sentences") or []:
            if not isinstance(sentence, dict):
                continue
            for field in ("cites", "states"):
                values = sentence.get(field)
                if not isinstance(values, list):
                    continue
                new = []
                for value in values:
                    if isinstance(value, str) and value not in ids and value in names:
                        new.append(names[value])
                        resolved += 1
                    else:
                        new.append(value)
                sentence[field] = new
    return out, resolved


RANK = re.compile(r"(\d+)\s*순위")
_SCORE_TOKEN = re.compile(r"[+\-]?\d+\.\d{1,2}")


def _score_key(text: str) -> str:
    return text.replace("\u2212", "-").removeprefix("+")


def digest_sources(text: str) -> dict:
    """Rev. 15: from a `ply` answer, the handles that give each score ("+6.99") and each rank
    ("1순위" in a claim's `proves`). Scores: the played and best lines' handles first, then any
    other line's; ranks: claims shown as supported (or with no status)."""

    try:
        data = json.loads(text or "")
    except ValueError:
        return {"scores": {}, "ranks": {}}
    lines = data.get("lines") if isinstance(data, dict) else None
    main = {v["ref"] for v in (lines or {}).values()
            if isinstance(v, dict) and isinstance(v.get("ref"), str)}  # fmt: skip
    scores: dict[str, list[str]] = {}
    ranks: dict[int, list[str]] = {}

    def walk(value) -> None:
        if isinstance(value, dict):
            ref = value.get("ref")
            if isinstance(ref, str):
                if isinstance(value.get("score_text"), str):
                    scores.setdefault(_score_key(value["score_text"]), []).append(ref)
                if isinstance(value.get("proves"), str) and value.get("status") in (None, "supported"):
                    for n in RANK.findall(value["proves"]):
                        ranks.setdefault(int(n), []).append(ref)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(data)
    order = {k: sorted(set(v), key=lambda r: (r not in main, r)) for k, v in scores.items()}
    return {"scores": order, "ranks": {k: sorted(set(v)) for k, v in ranks.items()}}


def complete_cites(arguments: dict, sources: dict[int, dict],
                   game: Game) -> tuple[dict, list[str]]:  # fmt: skip
    """Rev. 15: a sentence that writes a score or a rank its ply's digest gives, under no handle
    the sentence cites, cites the first such handle too. The arguments as sent, and the handles
    added."""

    from calliope.agent.sentences import tokens

    out = json.loads(json.dumps(arguments))
    added: list[str] = []
    subjects = out["items"] if isinstance(out.get("items"), list) else [out]
    for subject in subjects:
        if not isinstance(subject, dict):
            continue
        source = sources.get(subject_ply(subject, game))
        if not source:
            continue
        for sentence in subject.get("sentences") or []:
            if not isinstance(sentence, dict) or not isinstance(sentence.get("text"), str):
                continue
            cites = sentence.get("cites")
            if not isinstance(cites, list):
                continue
            wanted = [source["scores"].get(_score_key(t)) or []
                      for t in tokens(sentence["text"]) if _SCORE_TOKEN.fullmatch(t)]  # fmt: skip
            wanted += [source["ranks"].get(int(n)) or [] for n in RANK.findall(sentence["text"])]
            for refs in wanted:
                if refs and not any(r in cites for r in refs):
                    cites.append(refs[0])
                    added.append(refs[0])
    return out, added


def drop_lone_handles(arguments: dict) -> tuple[dict, list[str]]:
    """Rev. 17: a comparison (`k`) or fact (`f`) handle in a sentence's `cites` or `states`, which
    the server refuses as a citation by itself, is dropped; the handles dropped."""

    lone = re.compile(rf"[{''.join(TIER2_DROPPED)}]\d+\.[0-9a-f]{{24}}")  # the record's HANDLE has no `k`
    out = json.loads(json.dumps(arguments))
    dropped: list[str] = []
    subjects = out["items"] if isinstance(out.get("items"), list) else [out]
    for subject in subjects:
        if not isinstance(subject, dict):
            continue
        for sentence in subject.get("sentences") or []:
            if not isinstance(sentence, dict):
                continue
            for field in ("cites", "states"):
                values = sentence.get(field)
                if not isinstance(values, list):
                    continue
                keep = []
                for value in values:
                    if isinstance(value, str) and lone.fullmatch(value):
                        dropped.append(value)
                    else:
                        keep.append(value)
                sentence[field] = keep
    return out, dropped


def digest_judgement(text: str) -> str | None:
    """Rev. 20: the subject judgement handle (`j...`) from a `ply` answer."""

    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    j_ref = data.get("judgement") if isinstance(data, dict) else None
    return j_ref if isinstance(j_ref, str) else None


_SENTENCE_SCHEMA = {
    "type": "object",
    "required": ["text", "class", "cites"],
    "properties": {
        "text": {"type": "string"},
        "class": {"type": "string", "enum": ["sourced", "interpretation"]},
        "cites": {"type": "array", "items": {"type": "string"}},
    },
}
_KIND = {"type": "string", "enum": ["fact", "inference"],
         "description": "sourced only: a fact one source states, or an inference tying cited facts"}  # fmt: skip
_SENTENCE_SCHEMA_KINDS = {**_SENTENCE_SCHEMA,
                          "properties": {**_SENTENCE_SCHEMA["properties"], "kind": _KIND}}  # fmt: skip


def _codes_only_tools(tools: list[dict], tier: int, kinds: bool = False) -> list[dict]:
    """Rev. 20: strip verbose schema fields from `submit_commentary` so the writer / tier-1 batch
    model submits only `ply` (or `items`) and `sentences` with `text`, `class`, and `cites`."""

    sentence = _SENTENCE_SCHEMA_KINDS if kinds else _SENTENCE_SCHEMA  # rev. 24
    out = []
    for tool in tools:
        fn = tool.get("function") or {}
        if fn.get("name") != "submit_commentary":
            out.append(tool)
            continue
        if tier == 1:
            params = {
                "type": "object",
                "required": ["items"],
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["ply", "sentences"],
                            "properties": {
                                "ply": {"type": "integer"},
                                "sentences": {"type": "array", "items": sentence},
                            },
                        },
                    }
                },
            }
            desc = (
                "Submit commentary items for plies in this batch (`items` only: each item has "
                "`ply` and `sentences` with `text`, `class`, `cites`)."
            )
        else:
            params = {
                "type": "object",
                "required": ["ply", "sentences"],
                "properties": {
                    "ply": {"type": "integer"},
                    "sentences": {"type": "array", "items": sentence},
                },
            }
            desc = (
                "Submit commentary for this move (`ply` and `sentences` with `text`, `class`, "
                "`cites`)."
            )
        out.append({"type": "function", "function": fn | {"description": desc, "parameters": params}})
    return out


def _ensure_judgement_cites(
    arguments: dict, ply_judgements: dict[int, str], game: Game
) -> tuple[dict, list[str]]:
    """Rev. 20: ensure each subject whose ply has a judgement handle cites it in a sentence."""

    from calliope.agent.record import HANDLE

    out = json.loads(json.dumps(arguments))
    added: list[str] = []
    subjects = out["items"] if isinstance(out.get("items"), list) else [out]
    for subject in subjects:
        if not isinstance(subject, dict):
            continue
        ply = subject_ply(subject, game)
        j_ref = ply_judgements.get(ply) if ply is not None else None
        if not isinstance(j_ref, str):
            continue
        sentences = [s for s in subject.get("sentences") or [] if isinstance(s, dict)]
        if not sentences:
            continue
        j_short = j_ref.split(".", 1)[0]
        explicit_j: dict[str, str] = {}
        for prop in subject.get("propositions") or []:
            if (
                isinstance(prop, dict)
                and prop.get("kind") == "judgement"
                and isinstance(prop.get("id"), str)
            ):
                explicit_j[prop["id"]] = str(prop.get("judgement") or "")
        if any(
            isinstance(s.get("cites"), list)
            and any(
                c in (j_ref, j_short) or explicit_j.get(c) in (j_ref, j_short)
                for c in s["cites"]
                if isinstance(c, str)
            )
            for s in sentences
        ):
            continue

        def _has_judgement(sentence: dict, explicit_j: dict[str, str] = explicit_j) -> bool:
            cites = sentence.get("cites")
            if not isinstance(cites, list):
                return False
            for cite in cites:
                if not isinstance(cite, str):
                    continue
                if cite in explicit_j:
                    return True
                base = cite.split(":", 1)[0]
                if base.startswith("j") and (HANDLE.fullmatch(base) or re.fullmatch(r"j\d+", base)):
                    return True
            return False

        target = next(
            (s for s in sentences if isinstance(s.get("cites"), list) and not _has_judgement(s)),
            None,
        )
        if target is None:
            target = next((s for s in sentences if not _has_judgement(s)), None)
        if target is None:
            continue
        if not isinstance(target.get("cites"), list):
            target["cites"] = []
        target["cites"].append(j_ref)
        added.append(j_ref)
    return out, added


def subjects_of(arguments: dict) -> list:
    """Every subject of a `submit_commentary` call: its `items`, or the call itself."""

    if "items" in arguments:
        items = arguments.get("items")
        return list(items) if isinstance(items, list) else [None]
    return [arguments]


# -- LT-D §5.1–5.2: typed claims and the checker ----------------------------------------------


def claims_of(reply: str) -> list | None:
    """The claims block of a facts reply (H1): the last JSON object holding `claims`, fenced or
    not; None when there is none or it is not a list."""

    candidates = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", reply or "", re.DOTALL)
    start = (reply or "").rfind('{"claims"')
    if start >= 0:
        candidates.append(reply[start:])
    for text in reversed(candidates):
        for end in range(len(text), 0, -1):
            if text[end - 1] != "}":
                continue
            try:
                block = json.loads(text[:end])
            except ValueError:
                continue
            if isinstance(block, dict) and isinstance(block.get("claims"), list):
                return block["claims"]
            break
    return None


def _strip_move(text) -> str:
    text = re.sub(r"^\d+\.(\.\.)?", "", str(text or "").strip())
    return text.rstrip("+#!?")


def _names(values) -> set[str]:
    """Pieces by name, case aside: the role (attacker, defender) fixes the colour, and an agent may
    write a black king `Kg8` as the guide's notation does."""

    return {str(v).split()[0].lower() for v in values or []}


def check_claim(claim: dict, kind: str | None, item) -> tuple[str, object]:
    """One claim against the record its handle serves (H2): `agrees`, `disagrees` with the
    record's value, or `unbacked` (the record holds no such value). Never the prose."""

    from calliope.agent.lines import favours, ledger, rank_key, square_entry

    what = claim.get("kind")
    try:
        if what in ("line_net", "line_capture", "piece_at_end"):
            if kind != "explored_line" or not isinstance(item, dict):
                return "unbacked", f"{claim.get('ref')} is not an explored line"
            book = item.get("ledger") or ledger(item.get("plies") or [], item["start"]["fen"])
            if what == "line_net":
                held = book["net"].get(claim.get("side"))
                return ("agrees" if held == claim.get("value") else "disagrees"), held
            if what == "line_capture":
                taken = [(p["side"], (p.get("captured") or {}).get("piece"),
                          (p.get("captured") or {}).get("square"))
                         for p in book["plies"] if p.get("captured")]  # fmt: skip
                want = (claim.get("by"), claim.get("piece"), claim.get("square"))
                return ("agrees" if want in taken else "disagrees"), taken
            board = chess.Board(item["end"]["fen"])
            piece = board.piece_at(chess.parse_square(str(claim.get("square"))))
            held = (
                None
                if piece is None
                else ("white" if piece.color else "black", chess.piece_name(piece.piece_type))
            )
            want = (claim.get("side"), claim.get("piece"))
            return ("agrees" if held == want else "disagrees"), held
        if what in ("defenders", "attackers"):
            pieces = (item or {}).get("pieces") if isinstance(item, dict) else None
            entry = (
                item.get("entry")
                if kind == "board_item"
                and isinstance(item, dict)
                and isinstance(item.get("entry"), dict)
                else None
            )
            if entry is not None:
                square = str(claim.get("square") or entry.get("square") or "")
                if entry.get("square") and square != str(entry.get("square")):
                    return (
                        "unbacked",
                        f"{claim.get('ref')} is for {entry.get('square')}, not {square}",
                    )
            elif kind == "fact" and isinstance(pieces, list):
                square = str(claim.get("square"))
                entry = square_entry(square, pieces, None)
            else:
                return "unbacked", f"{claim.get('ref')} is not a pieces or square record"
            role = entry.get(what)
            if role is None:  # an empty square has attackers only
                return "unbacked", f"{square} is empty: it has no {what}"
            if isinstance(role, dict):
                side = claim.get("side")
                role = role.get(side, []) if side else role["white"] + role["black"]
            held = sorted(_names(x["piece"] for x in role))
            return ("agrees" if set(held) == _names(claim.get("value")) else "disagrees"), held
        if what == "better_for_mover":
            table = (item or {}).get("ranking") if isinstance(item, dict) else None
            moves = (table or {}).get("moves")
            if kind != "comparison" or not isinstance(moves, list):
                return "unbacked", f"{claim.get('ref')} is not a ranking"
            # LT review F3: the scores, not the places: a tie is not "better"
            score = {_strip_move(m.get("move")): m.get("for_mover") for m in moves}
            a = score.get(_strip_move(claim.get("move")))
            b = score.get(_strip_move(claim.get("than")))
            ka, kb = rank_key(a, table.get("for")), rank_key(b, table.get("for"))
            if ka is None or kb is None:  # unranked, or not in the ranking
                return "unbacked", {"ranked": list(score)}
            return ("agrees" if ka > kb else "disagrees"), {"for_mover": [a, b]}
        if what == "score":
            if kind != "search_line" or not isinstance(item, dict):
                return "unbacked", f"{claim.get('ref')} is not an engine line"
            held = favours(item.get("score"))
            return ("agrees" if held == claim.get("favours") else "disagrees"), held
    except (KeyError, TypeError, ValueError) as error:
        return "unbacked", f"the record cannot answer it: {error}"
    return "unbacked", f"no claim kind {what!r}; kinds: {', '.join(CLAIM_KINDS)}"


def _side_material_refs(raw) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {
        side: ref
        for side, ref in raw.items()
        if side in ("white", "black") and isinstance(ref, str) and ref
    }


def _summary(kind: str | None, item, claim: dict) -> object:
    """What the judge reads of a cited record (H3): a ledger outcome, a square entry, a ranking, a
    score."""

    from calliope.agent.lines import ledger, outcome, square_entry

    if not isinstance(item, dict):
        return None
    if kind == "explored_line":
        book = item.get("ledger") or ledger(item.get("plies") or [], item["start"]["fen"])
        out = {"moves": [p["san"] for p in book["plies"]], **outcome(book)}
        if isinstance(item.get("ledger"), dict):
            if isinstance(item["ledger"].get("ref"), str):
                out["material_ref"] = item["ledger"]["ref"]
            side_refs = _side_material_refs(item["ledger"].get("side_refs"))
            if side_refs:
                out["material_refs"] = side_refs
        return out
    if kind == "board_item" and isinstance(item.get("entry"), dict):
        return dict(item["entry"], ref=claim.get("ref"))
    if kind == "fact" and isinstance(item.get("pieces"), list):
        return square_entry(str(claim.get("square")), item["pieces"], None)
    if kind == "comparison":
        rank_source = (item.get("ranking") or {}).get("source")
        lines = item.get("lines") or {}
        move_refs: dict[str, str] = {}
        for role in ("best", "played"):
            line_entry = lines.get(role)
            if isinstance(line_entry, dict) and isinstance(line_entry.get("ref"), str):
                first_mv = (line_entry.get("moves") or [None])[0]
                if isinstance(first_mv, str):
                    move_refs[_strip_move(first_mv)] = line_entry["ref"]
        for cand in lines.get("candidates") or []:
            if isinstance(cand, dict) and isinstance(cand.get("ref"), str):
                mv = cand.get("move") or (cand.get("moves") or [None])[0]
                if isinstance(mv, str):
                    move_refs[_strip_move(mv)] = cand["ref"]
        out_moves = []
        for m in (item.get("ranking") or {}).get("moves") or []:
            row = {
                k: m.get(k)
                for k in ("move", "rank", "for_mover", "vs_played", "white_view", "score_ref")
                if k not in ("white_view", "score_ref") or isinstance(m.get(k), str)
            }
            src = m.get("source") or rank_source
            if isinstance(src, str):
                row["source"] = src
            if src in ("search", "board"):
                m_ref = move_refs.get(_strip_move(m.get("move")))
                if isinstance(m_ref, str) and m_ref != m.get("score_ref"):
                    row["move_ref"] = m_ref
            out_moves.append(row)
        return out_moves
    if kind == "search_line":
        return {
            "score": item.get("score"),
            "move": (item.get("move") or {}).get("san"),
            "source": "analysis" if "search" in item else "search",
        }
    return None


async def read_record(session, game_id: str, ref, log,
                      before: str | None = None) -> tuple[str | None, object]:  # fmt: skip
    """A record through the server's `detail`, as the harness's own call (`harness_call`, review
    F3): logged so the run checker pairs it with the server's line; never shown to the agent."""

    if not isinstance(ref, str):
        return None, None
    line = {"type": "harness_call", "tool": "detail", "ref": ref}
    if before is not None:  # made while the model's call `before` waits: the server has it first
        line["before"] = before
    async with held(session):  # rev. 22: the line and its call together (turns.py)
        log.write(line)
        result = await session.call_tool("detail", {"game": game_id, "ref": ref})
    text = "\n".join(getattr(c, "text", "") for c in (result.content or [])
                     if getattr(c, "type", None) == "text")  # fmt: skip
    if getattr(result, "isError", False):
        return None, None
    try:
        answer = json.loads(text)
    except ValueError:
        return None, None
    return answer.get("kind"), answer.get("item")


async def check_claims(
    session, game_id: str, claims, log, names: dict[str, str] | None = None
) -> tuple[list, list, list]:
    """H2: every claim checked; (results, problems, the agreeing claims with their records)."""

    if not isinstance(claims, list) or not claims:
        return [], [MESSAGES_NO_CLAIMS], []
    results, problems, checked = [], [], []
    for i, claim in enumerate(claims, start=1):
        claim = dict(claim) if isinstance(claim, dict) else {"kind": None}
        ref = claim.get("ref")
        if names and isinstance(ref, str) and ref in names:
            claim["ref"] = names[ref]
        kind, item = await read_record(session, game_id, claim.get("ref"), log)
        if kind is None:
            verdict, held = "unbacked", f"no record {claim.get('ref')!r}"
        else:
            verdict, held = check_claim(claim, kind, item)
        results.append({"n": i, "claim": claim, "result": verdict, "record": held})
        if verdict == "agrees":
            checked.append({"n": i, "claim": claim, "record": _summary(kind, item, claim)})
        else:
            problems.append(f"주장 {i} ({claim.get('kind')}): "
                            + (f"기록 {claim.get('ref')}의 값은 {json.dumps(held, ensure_ascii=False)}"
                               if verdict == "disagrees" else f"기록이 뒷받침하지 않음 — {held}"))  # fmt: skip
    return results, problems, checked


MESSAGES_NO_CLAIMS = "주장 블록이 없거나 JSON이 아님: 원인의 주장을 기록의 ref와 함께 블록으로 적어"


def judge_input(move: str, reply: str, checked: list) -> str:
    """H3: the judge reads the reply, the checked claims and their records (bounded)."""

    claims = json.dumps(checked, ensure_ascii=False)
    if len(claims) > JUDGE_RECORDS:
        claims = claims[:JUDGE_RECORDS] + "…"
    return f"장면: {move}\n\n## 해설자의 답\n{reply}\n\n## 확인된 주장과 기록\n{claims}"


_SIDE = {"white": "백", "black": "흑"}


def _signed(n) -> str:
    return f"{n:+d}" if isinstance(n, int) and not isinstance(n, bool) else str(n)


_PIECE_CODE = re.compile(r"([PNBRQKpnbrqk])([a-h][1-8])")
_PIECE_TEXT = re.compile(
    r"(white|black)\s+(pawn|knight|bishop|rook|queen|king)(?:\s+on)?\s+([a-h][1-8])",
    re.IGNORECASE,
)
_PIECE_KO = {
    "p": "폰",
    "n": "나이트",
    "b": "비숍",
    "r": "룩",
    "q": "퀸",
    "k": "킹",
    "pawn": "폰",
    "knight": "나이트",
    "bishop": "비숍",
    "rook": "룩",
    "queen": "퀸",
    "king": "킹",
}


def _citable_piece(label: object) -> str:
    """Rev. 20: turn fused labels like `Ng5` into `백 나이트 g5` so `b`-cited prose uses the
    citable square (`g5`) instead of a move-shaped SAN token."""

    text = str(label or "").strip()
    m = _PIECE_CODE.fullmatch(text)
    if m:
        letter, sq = m.groups()
        side = "백" if letter.isupper() else "흑"
        return f"{side} {_PIECE_KO[letter.lower()]} {sq}"
    m2 = _PIECE_TEXT.fullmatch(text)
    if m2:
        side_raw, piece_raw, sq = m2.groups()
        side = _SIDE.get(side_raw.lower(), side_raw)
        return f"{side} {_PIECE_KO[piece_raw.lower()]} {sq}"
    return text


def _pieces(values) -> str:
    names = [v.get("piece") or v.get("square") if isinstance(v, dict) else str(v)
             for v in values or []]  # fmt: skip
    return ", ".join(str(n) for n in names) if names else "없음"


def _citable_pieces(values) -> str:
    names = [
        _citable_piece(v.get("piece") or v.get("square") if isinstance(v, dict) else v)
        for v in values or []
    ]
    names = [n for n in names if n]
    return ", ".join(names) if names else "없음"


_EXPOSED_KO = {"exposed": "노출됨", "not_exposed": "안전", "undecided": "미정"}
_PAWN_FLAG_KO = {"passed": "통과 폰", "isolated": "고립 폰", "doubled": "겹친 폰", "backward": "뒤처진 폰"}
_FILE_STATE_KO = {
    "open": "열린 파일",
    "semi_open_white": "백 반열린 파일",
    "semi_open_black": "흑 반열린 파일",
    "closed": "닫힌 파일",
}
_SQUARE_RE = re.compile(r"^[a-h][1-8]$")


def _square_values(val) -> list[str]:
    if isinstance(val, str):
        return [val] if _SQUARE_RE.fullmatch(val) else []
    if isinstance(val, list):
        out: list[str] = []
        for item in val:
            out.extend(_square_values(item))
        return out
    return []


def _uci_path_after(
    base_uci: list[str], san_moves: list[str], start_fen: str | None = None
) -> list[str] | None:
    """Resolve `san_moves` played after `base_uci` into a full root-based UCI path."""

    board = chess.Board(start_fen) if start_fen else chess.Board()
    out: list[str] = []
    try:
        for uci in base_uci:
            move = chess.Move.from_uci(str(uci))
            if move not in board.legal_moves:
                return None
            board.push(move)
            out.append(move.uci())
        for raw in san_moves:
            san = re.sub(r"^(?:\d+\.(?:\.\.)?|\.\.\.)\s*", "", str(raw or "").strip())
            if not san:
                return None
            move = board.parse_san(san)
            board.push(move)
            out.append(move.uci())
    except ValueError:
        return None
    return out


def _position_tag(
    from_root: list[str] | None, game: Game | None = None, ply: int | None = None
) -> str | None:
    """Format an unambiguous mainline or variation label from a `from_root` UCI path."""

    from calliope.agent.digest import numbered

    def _numbered_tail(board: chess.Board, ucis: list[str]) -> str:
        parts: list[str] = []
        for uci in ucis:
            try:
                mv = chess.Move.from_uci(str(uci))
                san = board.san(mv)
                side = "white" if board.turn else "black"
                parts.append(numbered(board.fullmove_number, side, san))
                board.push(mv)
            except ValueError:
                parts.append(str(uci))
        return " ".join(parts)

    if isinstance(from_root, list):
        if game is not None:
            common = 0
            while (
                common < len(from_root)
                and common < len(game.uci)
                and from_root[common] == game.uci[common]
            ):
                common += 1
            if common == len(from_root):
                if common == 0:
                    return "초기 국면(ply 0)"
                return f"본선 ply {common}({game.san[common - 1]} 후)"
            board = chess.Board(getattr(game, "start_fen", chess.STARTING_FEN))
            for uci in from_root[:common]:
                try:
                    board.push_uci(str(uci))
                except ValueError:
                    break
            tail = _numbered_tail(board, from_root[common:])
            return f"변화선(ply {common}→{len(from_root)}: {tail})"
        if not from_root:
            return "초기 국면(ply 0)"
        tail = _numbered_tail(chess.Board(), from_root)
        return f"국면(ply {len(from_root)}: {tail})"
    if isinstance(ply, int) and not isinstance(ply, bool):
        return f"ply {ply}"
    return None


def _render_citable_fact(entry: dict, game: Game | None = None) -> str | None:
    """Summarize a `facts().citable` board_item with S3-safe square/integer tokens."""

    ref = entry.get("ref")
    props = [p for p in entry.get("propositions") or [] if isinstance(p, dict)]
    if not isinstance(ref, str) or not props:
        return None
    short = ref.split(".", 1)[0]
    parts: list[str] = []
    for p in props:
        kind = p.get("kind")
        if kind == "check":
            checkers = [
                c
                for c in p.get("checkers") or []
                if isinstance(c, str) and _SQUARE_RE.fullmatch(c)
            ]
            parts.append(f"체크 중(공격자 {', '.join(checkers)})" if checkers else "체크 아님")
        elif kind == "legal_moves":
            cnt = p.get("count")
            if isinstance(cnt, int) and not isinstance(cnt, bool):
                parts.append(f"합법수 {cnt}개")
        elif kind == "exposed":
            sq = p.get("piece")
            st = _EXPOSED_KO.get(p.get("exposed"), str(p.get("exposed") or ""))
            gain = p.get("gain")
            if isinstance(gain, int) and not isinstance(gain, bool):
                parts.append(f"칸 {sq} {st}(교환 이득 {gain})")
            elif gain == "IN_CHECK":
                parts.append(f"칸 {sq} {st}(체크)")
            else:
                parts.append(f"칸 {sq} {st}")
        elif kind == "pawn":
            sq = p.get("square")
            fl = _PAWN_FLAG_KO.get(p.get("flag"), str(p.get("flag") or ""))
            parts.append(f"칸 {sq} 폰({fl})")
        elif kind == "file":
            fn = p.get("file")
            st = _FILE_STATE_KO.get(p.get("state"), str(p.get("state") or ""))
            parts.append(f"{fn}파일({st})")
        elif kind == "pattern":
            pname = p.get("pattern")
            participants = p.get("participants") if isinstance(p.get("participants"), dict) else {}
            kv = []
            for k, v in participants.items():
                sqs = _square_values(v)
                if sqs:
                    kv.append(f"{k}={','.join(sqs)}")
            detail_p = f"({'; '.join(kv)})" if kv else ""
            parts.append(f"패턴 {pname}{detail_p}")
    if not parts:
        return None
    label = entry.get("label") or props[0].get("kind") or "facts"
    pos_tag = entry.get("position") or _position_tag(
        entry.get("from_root"), game, entry.get("ply")
    )
    head_parts = [p for p in (label, pos_tag, short) if p]
    return f"- 국면 사실 ({', '.join(head_parts)}): {'; '.join(parts)}. 이 기록의 위치에서의 사실임. [인용코드: {short}]"


def render_checked(
    checked: list,
    *,
    codes_only: bool = False,
    square_refs: dict[tuple[str | tuple[str, ...], str], str] | None = None,
    ref_positions: dict[str, tuple[str, ...]] | None = None,
    line_materials: dict[str, str | dict[str, str]] | None = None,
    citable_facts: list[dict] | None = None,
    score_roots: dict[str, list[str]] | None = None,
    game: Game | None = None,
) -> str:
    """Rev. 19: the checked claims as the writer reads them, one line each, written by code from
    the records' summaries: a line's standing (who is ahead) apart from its change, its last move,
    a square's attackers and defenders, a ranking's order for the mover, a score's side."""

    def _ref(value):
        return value.split(".", 1)[0] if codes_only and isinstance(value, str) else value

    out = []
    for entry in checked:
        claim, record = entry.get("claim") or {}, entry.get("record")
        ref = claim.get("ref")
        head = f"- 주장 {entry.get('n')} ({claim.get('kind')}, {_ref(ref)}): "
        if isinstance(record, dict) and "standing" in record and "net" in record:
            moves = record.get("moves") or []
            standing, net = record["standing"], record["net"]
            start = (standing.get("start") or {}).get("white_minus_black")
            end = (standing.get("end") or {}).get("white_minus_black")
            leader = {"white": "백이 앞섬", "black": "흑이 앞섬", "level": "물질 같음"}.get(
                standing.get("leader_at_end"), standing.get("leader_at_end"))  # fmt: skip
            captured = record.get("captured") or {}
            side_refs = _side_material_refs(record.get("material_refs"))
            mat_ref = None
            if not side_refs:
                rec_mat = record.get("material_ref")
                if isinstance(rec_mat, str):
                    mat_ref = rec_mat
                else:
                    mat_entry = (
                        line_materials.get(ref)
                        if (line_materials and isinstance(ref, str))
                        else None
                    )
                    side_refs = _side_material_refs(mat_entry)
                    if not side_refs and isinstance(mat_entry, str):
                        mat_ref = mat_entry
            if codes_only and side_refs:
                w_code = f" [물질 코드: {_ref(side_refs['white'])}]" if "white" in side_refs else ""
                b_code = f" [물질 코드: {_ref(side_refs['black'])}]" if "black" in side_refs else ""
                change_text = (
                    f"백 {_signed(net.get('white'))}{w_code}, "
                    f"흑 {_signed(net.get('black'))}{b_code}"
                )
                mat_note = ""
            else:
                change_text = f"백 {_signed(net.get('white'))}, 흑 {_signed(net.get('black'))}"
                mat_note = (
                    f" [물질 코드: {_ref(mat_ref)}]"
                    if codes_only and isinstance(mat_ref, str)
                    else ""
                )
            out.append(
                head + f"수순 {' '.join(moves)} (마지막 수 {moves[-1] if moves else '없음'}; 그 뒤는 "
                f"이 기록에 없음). 형세(백−흑): 시작 {_signed(start)} → 끝 {_signed(end)} ({leader}). "
                f"변화(시작 대비 얻고 잃은 양): {change_text}. 백이 잡은 것: {_pieces(captured.get('by_white'))}; "
                f"흑이 잡은 것: {_pieces(captured.get('by_black'))}.{mat_note}"
            )
        elif isinstance(record, dict) and "attackers" in record:
            att, dfn = record.get("attackers"), record.get("defenders")
            if isinstance(att, dict):  # an empty square: attackers by side
                att = (att.get("white") or []) + (att.get("black") or [])
            fmt_list = _citable_pieces if codes_only else _pieces
            piece_desc = (
                _citable_piece(record.get("piece"))
                if codes_only and record.get("piece")
                else (record.get("piece") or "빈 칸")
            )
            line = (
                head
                + f"칸 {record.get('square')} ({piece_desc}): 공격자 {fmt_list(att)}"
            )
            if dfn is not None:
                line += f"; 수비자 {fmt_list(dfn)}"
            if record.get("absolutely_pinned"):
                pinner = record["absolutely_pinned"].get("pinner")
                line += f"; 절대 핀 ({_citable_piece(pinner) if codes_only else pinner})"
            note = ""
            if codes_only:
                b_ref = (
                    record.get("ref")
                    if isinstance(record.get("ref"), str) and record["ref"].startswith("b")
                    else None
                )
                if b_ref is None and square_refs and isinstance(record.get("square"), str):
                    sq = record["square"]
                    b_ref = square_refs.get((ref, sq))
                    if b_ref is None and ref_positions and isinstance(ref, str) and ref in ref_positions:
                        b_ref = square_refs.get((ref_positions[ref], sq))
                if isinstance(b_ref, str):
                    note = f" [인용코드: {_ref(b_ref)}]"
                elif isinstance(ref, str) and ref.startswith("f"):
                    note = " (f… 코드는 단독 인용 불가; squares/board의 b… 코드를 사용)"
            out.append(
                line + ". 이 기록의 위치에서의 관계이고, 그 관계가 언제 생겼는지는 말하지 않음." + note
            )
        elif isinstance(record, list):  # a ranking, best first for the mover
            if codes_only:
                def _score_entry(m: dict) -> str:
                    wv = m.get("white_view")
                    s_ref = m.get("score_ref")
                    move_ref = m.get("move_ref")
                    src = m.get("source")
                    origin = (
                        "별도 탐색 "
                        if src == "search"
                        else ("본 분석 " if src == "analysis" else "")
                    )
                    codes = []
                    if isinstance(s_ref, str) and isinstance(wv, str):
                        codes.append(
                            f"평가 코드: {_ref(s_ref)}"
                            if isinstance(move_ref, str)
                            else f"코드: {_ref(s_ref)}"
                        )
                    if isinstance(move_ref, str):
                        codes.append(f"수 코드: {_ref(move_ref)}")
                    code_note = f" [{', '.join(codes)}]" if codes else ""
                    if isinstance(wv, str):
                        detail_text = f"{origin}백 기준 {wv}{code_note}"
                    else:
                        detail_text = f"{origin}{m.get('for_mover')}{code_note}"
                    return f"{m.get('move')} ({detail_text})"

                items = "; ".join(_score_entry(m) for m in record if isinstance(m, dict))
                out.append(
                    head
                    + f"두는 쪽 기준 후보 평가: {items}. (k… 코드는 단독 인용 불가; 각 수의 백 기준 "
                    "평가치는 해당 s… 코드로 인용하고 수 코드(x…)가 있으면 수와 함께 인용할 것; "
                    "별도 탐색으로 표시된 수치는 본 분석이 아니라 별도 탐색 결과임을 밝힐 것; "
                    "평가 차이·'1순위' 등 순위 표현은 별도 순위 클레임(c…)이 있을 때만 사용)"
                )
            else:
                ranked = ", ".join(
                    f"{m.get('rank')}. {m.get('move')} ({m.get('for_mover')}, 둔 수 대비 "
                    f"{m.get('vs_played')})"
                    for m in record
                    if isinstance(m, dict)
                )
                out.append(head + f"두는 쪽 기준 순위 {ranked}. 순위는 이 목록의 것만 쓸 수 있음.")
        elif isinstance(record, dict) and "score" in record:
            side = _SIDE.get(claim.get("favours"))
            fav = f"{side}에 유리" if side else "어느 쪽에도 기울지 않음"
            if codes_only:
                from calliope.agent.lines import score_text

                src = record.get("source")
                move = record.get("move")
                sc_val = (
                    score_text(record.get("score"))
                    if isinstance(record.get("score"), dict)
                    else None
                )
                sc_str = sc_val if isinstance(sc_val, str) else json.dumps(record.get("score"))
                if src == "analysis":
                    mv_desc = f"루트에서 {move} 선택 시 " if move else "루트 국면 "
                    out.append(
                        head + f"{mv_desc}본 분석 백 기준 평가 {sc_str}, {fav} [코드: {_ref(ref)}]."
                    )
                elif src == "search":
                    root_path = (
                        (score_roots or {}).get(ref) if isinstance(ref, str) else None
                    )
                    if root_path is None and isinstance(record.get("root_path"), list):
                        root_path = record["root_path"]
                    root_tag = _position_tag(root_path, game) or "탐색 루트 국면"
                    reply_note = f"(첫 응수 {move} 기준)" if move else ""
                    out.append(
                        head
                        + f"{root_tag}에서의 별도 탐색 백 기준 평가 {sc_str}{reply_note}, {fav} "
                        f"[코드: {_ref(ref)}]. (별도 탐색 결과이며 루트 국면 기준 평가임을 밝힐 것)"
                    )
                else:
                    mv_desc = f"{move} 선택에 대한 " if move else ""
                    out.append(
                        head + f"{mv_desc}백 기준 평가 {sc_str}, {fav} [코드: {_ref(ref)}]."
                    )
            else:
                out.append(head + f"{record.get('move')} 뒤 평가 {json.dumps(record.get('score'))}, {fav}.")
        else:
            out.append(head + json.dumps(record, ensure_ascii=False))
    if codes_only and citable_facts:
        for entry in citable_facts:
            if isinstance(entry, dict):
                line = _render_citable_fact(entry, game=game)
                if line:
                    out.append(line)
    return "\n".join(out) if out else "(확인된 주장 없음)"


# -- LT-D §5.5: the sentence check at submission -------------------------------------------------


def sentences_of(arguments: dict) -> list[str]:
    """The sentences of a `submit_commentary` call as the server reads it (re-review R3: after
    `normalized`), in order: each item's, or the call's own."""

    arguments = normalized(arguments)
    subjects = arguments["items"] if isinstance(arguments.get("items"), list) else [arguments]
    out = []
    for subject in subjects:
        for sentence in (subject or {}).get("sentences") or [] if isinstance(subject, dict) else []:
            if isinstance(sentence, dict) and isinstance(sentence.get("text"), str):
                out.append(sentence["text"])
    return out


VERDICTS = ("ok", "contradicts", "unbacked")


def _parse_sentences(text: str, count: int) -> list | None:
    """The rows of a sentence check's answer, or None when it is not whole (LT review F2): every
    sentence 1..count judged exactly once, each verdict one of `VERDICTS`. A partial, duplicated or
    misnumbered answer is unreadable, never a pass."""

    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None
    try:
        block = json.loads(match.group(0))
    except ValueError:
        return None
    rows = block.get("sentences") if isinstance(block, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return None
    numbers = [r.get("n") for r in rows]
    if (
        sorted(n for n in numbers if isinstance(n, int) and not isinstance(n, bool))
        != list(range(1, count + 1))
        or len(numbers) != count
    ):
        return None
    if any(r.get("verdict") not in VERDICTS for r in rows):
        return None
    return rows


def check_sentences(model, system: str, sentences: list[str], checked: list,
                    budget: int | None = None) -> tuple[dict, dict]:  # fmt: skip
    """H5: one request (asked again once when unreadable): each sentence `ok`, `contradicts` or
    `unbacked` against the checked claims."""

    listed = "\n".join(f"{c['n']}. {json.dumps(c['claim'], ensure_ascii=False)} → "
                        f"{json.dumps(c['record'], ensure_ascii=False)[:400]}" for c in checked)  # fmt: skip
    numbered_sentences = "\n".join(f"{i}. {t}" for i, t in enumerate(sentences, start=1))
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": f"## 확인된 주장\n{listed or '(없음)'}\n\n"
                                            f"## 문장\n{numbered_sentences}"}]  # fmt: skip
    usage = {"cost": 0.0, "input_tokens": 0, "output_tokens": 0}
    if not sentences:  # nothing to read: no request
        return {"sentences": [], "bad": []}, usage
    text = ""
    for asked in range(2):
        if (
            asked
            and budget is not None
            and usage["input_tokens"] + usage["output_tokens"] >= budget
        ):
            break
        answer = model.complete(messages, [])
        for key in usage:
            usage[key] += answer.usage.get(key) or 0
        text = answer.message.get("content") or ""
        rows = _parse_sentences(text, len(sentences))
        if rows is not None:
            bad = [r for r in rows if isinstance(r, dict)
                   and r.get("verdict") in ("contradicts", "unbacked")]  # fmt: skip
            return {"sentences": rows, "bad": bad}, usage
    return {"unreadable": True, "raw": text[:500]}, usage


_K_HANDLE = re.compile(r"\bk\d+\.[0-9a-f]{24}\b")


class Gate:
    """HS-D §2 (review B2): `(phase, current_ply)`; a submit passes only at the current moment's
    submit step with every subject the current moment."""

    def __init__(self, session, game: Game, log, game_id: str | None = None) -> None:
        self.session = session
        self.game = game
        self.log = log
        self.game_id = game_id  # HS review F1: a submit names this game, nothing else
        self.phase = "facts"
        self.current_ply: int | None = None
        self.blocked = 0
        self.next_call_id = None  # set by `run._loop` before each call (the checker's id)
        self.submitted = False  # A2: the current moment has an accepted submission
        self.messages = MESSAGES
        self.sentence_check = None  # LT-D §5.5: async (sentences, checked) → (verdict, usage)
        self.checked: list = []  # the moment's checked claims (H2)
        self.holds = 0
        self.hold_on = ("contradicts", "unbacked")  # set by the loop from the revision (A12)
        self.state = "not_run"  # passed | unreadable | exhausted | not_run (re-review R3)
        self.frame_check = None  # AF-D §4: async (arguments) → the frame check's verdict
        self.hide_full = False  # TB-D B3 (rev. 9): `view` dropped from every call
        self.cap: int | None = None  # TB-D B3 (rev. 9): a tool answer above it is refused
        self.accepted: dict[int, list[str]] = {}  # TB-D B1: each moment's accepted sentences
        self.cited: dict[int, list[str]] = {}  # WG-D §3: each accepted subject's cited handles
        self.current_plies: list[int] | None = None  # WG-D §2: a tier-1 batch's plies
        self.tier = 2  # WG-D §4: logged on the frame check's lines
        self.strip_handles = False  # rev. 13: a tier-1 sentence's text loses the handles it names
        self.end_when_all = False  # rev. 13: a batch ends once every ply of it is accepted
        self.short_refs: dict[int, dict[str, str]] | None = None  # rev. 14: short name → handle
        self.sources: dict[int, dict] | None = None  # rev. 15: a digest's scores and ranks → handles
        self.reviewed = False  # rev. 16: RV-1's corrections to tier 1
        self.tier2_lean = False  # rev. 17: tier 1's rewrites for tier 2 too
        self.moment_names: dict[str, str] = {}  # rev. 17: short name → handle, this moment's
        self.moment_shared: set[str] = set()  # a short name two handles share: never resolved
        self.ply_sources: dict[int, dict] = {}  # rev. 17: each `ply` answer's scores and ranks
        self.writer = False  # rev. 19: the submit step is a writing turn with `WRITER_TOOLS` only
        self.codes_only = False  # rev. 20: atomic code citations & lightweight submission
        self.ply_judgements: dict[int, str] = {}  # rev. 20: each `ply` answer's judgement ref
        self.square_refs: dict[tuple[str | tuple[str, ...], str], str] = {}
        self.ref_positions: dict[str, tuple[str, ...]] = {}
        self.line_materials: dict[str, str | dict[str, str]] = {}
        self.line_materials_ambiguous: set[str] = set()
        self.citable_facts: dict[str, dict] = {}
        self.score_roots: dict[str, list[str]] = {}
        self.turn_lock = None  # rev. 22: the run's lock (turns.py), shared by the moments' gates
        self.end_on_accept = False  # rev. 22: a tier-2 writer ends once its submission is accepted

    def fork(self) -> Gate:
        """Rev. 22: a moment's own gate. The game's state is shared (the accepted commentary, its
        cites, the `ply` answers' sources and judgements, the lock); the moment's is its own."""

        own = object.__new__(Gate)  # not copy.copy: `__getattr__` reads the session
        own.__dict__.update(self.__dict__)
        own.blocked, own.next_call_id = 0, None
        own.new_moment()
        return own

    def new_moment(self) -> None:
        self.checked, self.holds, self.state = [], 0, "not_run"
        self.moment_names, self.moment_shared = {}, set()
        self.square_refs, self.ref_positions, self.line_materials = {}, {}, {}
        self.line_materials_ambiguous = set()
        self.citable_facts = {}
        self.score_roots = {}

    def _record_line_material(self, x_ref: str, value: str | dict[str, str]) -> None:
        if x_ref in self.line_materials_ambiguous:
            return
        if x_ref in self.line_materials and self.line_materials[x_ref] != value:
            self.line_materials.pop(x_ref, None)
            self.line_materials_ambiguous.add(x_ref)
            return
        self.line_materials[x_ref] = value

    def _learn_refs(self, text: str) -> None:
        names = dict(short_names(text))
        if self.codes_only:
            seen: dict[str, set[str]] = {}
            for ref in _K_HANDLE.findall(text or ""):
                seen.setdefault(ref.split(".", 1)[0], set()).add(ref)
            for short, refs in seen.items():
                if len(refs) == 1:
                    names.setdefault(short, next(iter(refs)))
                else:
                    self.moment_names.pop(short, None)
                    self.moment_shared.add(short)
        for short, ref in names.items():
            if short in self.moment_shared:
                continue
            if self.moment_names.get(short, ref) != ref:
                self.moment_names.pop(short, None)
                self.moment_shared.add(short)
            else:
                self.moment_names[short] = ref

    def _learn(self, name: str, arguments, text: str) -> None:
        """Rev. 17: the handles a tier-2 answer wrote, by short name, and a `ply` answer's
        sources."""

        self._learn_refs(text)
        if name == "ply" and isinstance(arguments, dict) and isinstance(arguments.get("ply"), int):
            self.ply_sources[arguments["ply"]] = digest_sources(text)
            if self.codes_only:
                j_ref = digest_judgement(text)
                if j_ref is not None:
                    self.ply_judgements[arguments["ply"]] = j_ref
        if not self.codes_only or name not in ("facts", "squares", "compare_lines", "explore"):
            return
        try:
            data = json.loads(text or "")
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        from_root = (data.get("position") or {}).get("from_root")
        pos_key = tuple(str(m) for m in from_root) if isinstance(from_root, list) else None
        if name == "facts":
            pieces_ref = ((data.get("families") or {}).get("pieces") or {}).get("ref")
            if isinstance(pieces_ref, str) and pos_key is not None:
                self.ref_positions[pieces_ref] = pos_key
            pos_ply = (data.get("position") or {}).get("ply")
            for item in data.get("citable") or []:
                if not isinstance(item, dict):
                    continue
                b_ref = item.get("ref")
                if isinstance(b_ref, str) and b_ref.startswith("b"):
                    self.citable_facts[b_ref] = {
                        "label": str(item.get("label") or ""),
                        "from_root": list(pos_key) if pos_key is not None else None,
                        "ply": pos_ply if isinstance(pos_ply, int) and not isinstance(pos_ply, bool) else None,
                    }
        elif name == "squares":
            pieces_ref = (data.get("refs") or {}).get("pieces")
            if isinstance(pieces_ref, str) and pos_key is not None:
                self.ref_positions[pieces_ref] = pos_key
            for entry in data.get("squares") or []:
                if not isinstance(entry, dict):
                    continue
                sq, b_ref = entry.get("square"), entry.get("ref")
                if not isinstance(sq, str) or not isinstance(b_ref, str) or not b_ref.startswith("b"):
                    continue
                if isinstance(pieces_ref, str):
                    self.square_refs[(pieces_ref, sq)] = b_ref
                if pos_key is not None:
                    self.square_refs[(pos_key, sq)] = b_ref
        elif name == "compare_lines":
            base_ply = (data.get("from") or {}).get("ply")
            base_uci = (
                list(self.game.uci[:base_ply])
                if isinstance(base_ply, int)
                and not isinstance(base_ply, bool)
                and 0 <= base_ply <= len(self.game.uci)
                else None
            )
            if base_uci is not None:
                for m in (data.get("ranking") or {}).get("moves") or []:
                    if (
                        isinstance(m, dict)
                        and m.get("source") == "search"
                        and isinstance(m.get("score_ref"), str)
                    ):
                        uci = m.get("uci")
                        if isinstance(uci, str) and uci:
                            self.score_roots[m["score_ref"]] = [*base_uci, uci]
                        elif isinstance(m.get("move"), str):
                            path = _uci_path_after(base_uci, [m["move"]], self.game.start_fen)
                            if path is not None:
                                self.score_roots[m["score_ref"]] = path
            lines = data.get("lines")
            if isinstance(lines, dict):
                entries = [v for v in lines.values() if isinstance(v, dict)]
                entries += [c for c in lines.get("candidates") or [] if isinstance(c, dict)]
                for entry in entries:
                    x_ref = entry.get("ref")
                    if isinstance(x_ref, str):
                        side_refs = _side_material_refs(entry.get("material_refs"))
                        if side_refs:
                            self._record_line_material(x_ref, side_refs)
                        elif isinstance(entry.get("material_ref"), str):
                            self._record_line_material(x_ref, entry["material_ref"])
                    end = entry.get("end") if isinstance(entry.get("end"), dict) else {}
                    if (
                        base_uci is not None
                        and end.get("source") == "search"
                        and isinstance(end.get("score_ref"), str)
                    ):
                        at = end.get("end_score_at")
                        san_moves = list(entry.get("moves") or [])
                        if isinstance(at, int) and not isinstance(at, bool) and at >= 0:
                            san_moves = san_moves[:at]
                        path = _uci_path_after(base_uci, san_moves, self.game.start_fen)
                        if path is not None:
                            self.score_roots[end["score_ref"]] = path
        elif name == "explore":
            x_ref = data.get("ref")
            ledger_data = data.get("ledger") or {}
            if isinstance(x_ref, str):
                side_refs = _side_material_refs(ledger_data.get("side_refs"))
                if side_refs:
                    self._record_line_material(x_ref, side_refs)
                elif isinstance(ledger_data.get("ref"), str):
                    self._record_line_material(x_ref, ledger_data["ref"])
            search_data = data.get("search") if isinstance(data.get("search"), dict) else {}
            search_pos = (search_data.get("position") or {}).get("from_root")
            if isinstance(search_pos, list):
                root_uci = [str(m) for m in search_pos]
                for line in search_data.get("lines") or []:
                    if isinstance(line, dict) and isinstance(line.get("ref"), str):
                        self.score_roots[line["ref"]] = root_uci

    def _tier2_rewrites(self, arguments: dict) -> dict:
        """Rev. 17: tier 1's rewrites on a tier-2 submission, each logged."""

        arguments = normalized(arguments)
        logged: dict[str, object] = {}
        if self.codes_only and arguments.get("game") is None and self.game_id is not None:
            arguments = dict(arguments, game=self.game_id)
            logged["game_set"] = True
        if not isinstance(arguments.get("agent"), dict) or not isinstance(
            arguments["agent"].get("name"), str
        ):
            arguments = dict(arguments, agent={"name": "commentator"})
            logged["agent_set"] = True
        refs = {self.current_ply: dict(self.moment_names)}
        arguments, resolved = resolve_short_handles(arguments, refs, self.game)
        arguments, dropped = drop_lone_handles(arguments)
        arguments, removed = strip_cited_handles(arguments, keep_squares=True)
        arguments, added = complete_cites(arguments, self.ply_sources, self.game)
        j_added: list[str] = []
        if self.codes_only:
            arguments, j_added = _ensure_judgement_cites(arguments, self.ply_judgements, self.game)
        logged |= {
            k: v
            for k, v in (
                ("resolved", resolved),
                ("dropped", dropped),
                ("stripped", removed),
                ("added", added),
                ("judgement_added", j_added),
            )
            if v
        }
        if logged:
            self.log.write({"type": "tier2_rewrites", "tool_call_id": self.next_call_id,
                            "ply": self.current_ply, **logged})  # fmt: skip
        return arguments

    def allows(self, arguments: dict) -> tuple[bool, list]:
        arguments = normalized(arguments)  # A3: as the server reads them
        subjects = subjects_of(arguments)
        named = [subject_ply(s, self.game) for s in subjects]
        games = [arguments.get("game")] + [
            s.get("game") for s in subjects if isinstance(s, dict) and "game" in s
        ]
        allowed = set(self.current_plies) if self.current_plies else {self.current_ply}
        ok = (
            self.phase == "submit"
            and bool(subjects)
            and all(g == self.game_id for g in games)
            and all(p is not None and p in allowed for p in named)
        )
        return ok, named

    def done_early(self) -> bool:
        """Rev. 13: the batch has every ply accepted, so the loop needs no further answer."""

        if self.end_on_accept and not self.current_plies and self.phase == "submit":
            return self.submitted  # rev. 22: the moment's submission is in; nothing follows it
        return bool(self.end_when_all and self.current_plies
                    and all(p in self.accepted for p in self.current_plies))  # fmt: skip

    def _shown_plies(self) -> str:
        return ", ".join(map(str, self.current_plies)) if self.current_plies else str(self.current_ply)

    async def call_tool(self, name, arguments):
        if self.hide_full and isinstance(arguments, dict) and "view" in arguments:  # TB-D B3
            arguments = {k: v for k, v in arguments.items() if k != "view"}
            self.log.write({"type": "view_dropped", "tool_call_id": self.next_call_id,
                            "tool": name})  # fmt: skip
        if self.current_plies and self.reviewed and name not in TIER1_TOOLS:  # RV-1 P5-5
            self.log.write({"type": "tool_unsent", "tool_call_id": self.next_call_id, "tool": name,
                            "reason": "harness_gate", "tier": 1})  # fmt: skip
            text = f"지금은 {', '.join(TIER1_TOOLS)}만 쓸 수 있어."
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], isError=True)
        if self.writer and self.phase == "submit" and not self.current_plies \
                and name not in WRITER_TOOLS:  # rev. 19  # fmt: skip
            self.log.write({"type": "tool_unsent", "tool_call_id": self.next_call_id, "tool": name,
                            "reason": "harness_gate", "writer": True})  # fmt: skip
            text = f"쓰기 단계에서는 {', '.join(WRITER_TOOLS)}만 쓸 수 있어."
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], isError=True)
        if self.codes_only and name == "detail" and isinstance(arguments, dict):
            ref = arguments.get("ref")
            if isinstance(ref, str) and "." not in ref:
                if self.current_plies and self.short_refs is not None:
                    matches = {
                        self.short_refs[p][ref]
                        for p in self.current_plies
                        if p in self.short_refs and ref in self.short_refs[p]
                    }
                    if len(matches) == 1:
                        arguments = dict(arguments, ref=next(iter(matches)))
                elif ref in self.moment_names:
                    arguments = dict(arguments, ref=self.moment_names[ref])
        if name == "submit_commentary" and self.tier2_lean and not self.current_plies \
                and isinstance(arguments, dict):  # fmt: skip
            arguments = self._tier2_rewrites(arguments)
        if name == "submit_commentary":
            if self.current_plies and self.reviewed and isinstance(arguments, dict):
                arguments = normalized(arguments)  # RV-1 P5-9: `items` sent as a JSON string
            if self.current_plies and self.codes_only and isinstance(arguments, dict):
                t1_logged: dict[str, object] = {}
                if arguments.get("game") is None and self.game_id is not None:
                    arguments = dict(arguments, game=self.game_id)
                    t1_logged["game_set"] = True
                if not isinstance(arguments.get("agent"), dict) or not isinstance(
                    arguments["agent"].get("name"), str
                ):
                    arguments = dict(arguments, agent={"name": "commentator"})
                    t1_logged["agent_set"] = True
                if t1_logged:
                    self.log.write({"type": "tier1_rewrites", "tool_call_id": self.next_call_id,
                                    **t1_logged})  # fmt: skip
            ok, named = self.allows(arguments if isinstance(arguments, dict) else {})
            if not ok:
                self.blocked += 1
                self.log.write({"type": "tool_unsent", "tool_call_id": self.next_call_id,
                                "tool": name, "reason": "harness_gate",
                                "phase": self.phase, "current_ply": self.current_ply,
                                "subjects": named})  # fmt: skip
                key = "tier1_gate" if self.current_plies else "gate"
                text = self.messages[key].format(ply=self._shown_plies())
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=text)], isError=True
                )
            if self.current_plies and self.short_refs is not None and isinstance(arguments, dict):
                arguments, resolved = resolve_short_handles(arguments, self.short_refs,
                                                            self.game)  # fmt: skip
                if resolved:  # rev. 14: "j7" cites nothing the server knows (S2)
                    self.log.write({"type": "handles_resolved", "tool_call_id": self.next_call_id,
                                    "count": resolved})  # fmt: skip
            if self.current_plies and self.codes_only and isinstance(arguments, dict):
                arguments, dropped = drop_lone_handles(arguments)
                if dropped:
                    self.log.write({"type": "handles_dropped", "tool_call_id": self.next_call_id,
                                    "dropped": dropped})  # fmt: skip
            if self.current_plies and self.strip_handles and isinstance(arguments, dict):
                arguments, removed = strip_cited_handles(arguments, keep_squares=self.reviewed)
                if removed:  # rev. 13: "(j11)" in the text refuses the sentence (S3)
                    self.log.write({"type": "handles_stripped", "tool_call_id": self.next_call_id,
                                    "count": removed})  # fmt: skip
            if self.current_plies and self.sources is not None and isinstance(arguments, dict):
                arguments, added = complete_cites(arguments, self.sources, self.game)
                if added:  # rev. 15: "+6.99" citing only the judgement is refused (S3)
                    self.log.write({"type": "cites_completed", "tool_call_id": self.next_call_id,
                                    "count": len(added), "added": added})  # fmt: skip
            if self.current_plies and self.codes_only and isinstance(arguments, dict):
                arguments, j_added = _ensure_judgement_cites(
                    arguments, self.ply_judgements, self.game
                )
                if j_added:
                    self.log.write({"type": "judgement_added", "tool_call_id": self.next_call_id,
                                    "added": j_added})  # fmt: skip
            held = await self._sentences(arguments if isinstance(arguments, dict) else {})
            if held is not None:
                return held
        result = await self.session.call_tool(name, arguments)
        text = "\n".join(getattr(c, "text", "") for c in (result.content or [])
                         if getattr(c, "type", None) == "text")  # fmt: skip
        if name == "submit_commentary":  # A2: did the current moment get in?
            if accepted(text):
                self.submitted = True
                for ply, sentences, cites in accepted_subjects(normalized(arguments), text,
                                                               self.game, self.current_ply):  # fmt: skip
                    self.accepted[ply] = sentences
                    self.cited[ply] = cites
        elif self.cap is not None and len(text.encode("utf-8")) > self.cap:  # TB-D B3
            size = len(text.encode("utf-8"))
            ref = str((arguments or {}).get("ref") or "") if isinstance(arguments, dict) else ""
            detail = "refused_detail" if ref.startswith("x") else "refused_other"  # review N3
            key = {"detail": detail, "explore": "refused_length",
                   "compare_lines": "refused_length", "game_overview": "refused_overview",
                   "facts": "refused_facts"}.get(name, "refused_other")  # fmt: skip
            self.log.write({"type": "tool_refused", "tool_call_id": self.next_call_id,
                            "tool": name, "bytes": size, "cap": self.cap})  # fmt: skip
            if self.current_plies and "tier1_refused" in self.messages:  # WG-D §2
                key = "tier1_refused"
            message = self.messages[key].format(tool=name, size=size)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=message)],
                                   isError=True)  # fmt: skip
        if (
            self.tier2_lean
            and not self.current_plies
            and name != "submit_commentary"
            and not getattr(result, "isError", False)
            and not getattr(result, "is_error", False)
        ):
            self._learn(name, arguments, text)
        return result

    async def _sentences(self, arguments: dict):
        """H5: the call's sentences against the moment's checked claims; a hold answers the agent
        and logs `tool_unsent` (`reason: "sentence_check"`); after `HOLDS` holds the call goes
        unchecked (`exhausted`); an unreadable check sends it (`unreadable`)."""

        if self.frame_check is not None:
            return await self._frames(arguments)
        if self.sentence_check is None:
            return None
        if self.holds >= HOLDS:
            self.state = "exhausted"
            self.log.write({"type": "sentences", "ply": self.current_ply,
                            "call": self.next_call_id, "state": "exhausted"})  # fmt: skip
            return None
        verdict, usage = await self.sentence_check(sentences_of(arguments), self.checked)
        line = {"type": "sentences", "ply": self.current_ply, "call": self.next_call_id,
                "verdict": verdict, "usage": usage}  # fmt: skip
        if verdict.get("unreadable"):
            self.state = "unreadable"
            self.log.write(line | {"state": self.state})
            return None
        held = [r for r in verdict.get("bad") or [] if r.get("verdict") in self.hold_on]
        line["unbacked"] = sum(
            1 for r in verdict.get("bad") or [] if r.get("verdict") == "unbacked"
        )
        if not held:
            self.state = "passed"
            self.log.write(line | {"state": self.state})
            return None
        self.holds += 1
        self.log.write(line | {"state": "held"})
        self.log.write({"type": "tool_unsent", "tool_call_id": self.next_call_id,
                        "tool": "submit_commentary", "reason": "sentence_check",
                        "phase": self.phase, "current_ply": self.current_ply})  # fmt: skip
        problems = "; ".join(f"문장 {r.get('n')}: {r.get('verdict')}"
                             + (f" (주장 {r['claim']})" if r.get("claim") else "")
                             + (f" — {r['why']}" if r.get("why") else "")
                             for r in held)  # fmt: skip
        text = self.messages["held"].format(problems=problems)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], isError=True)

    async def _frames(self, arguments: dict):
        """AF-D §4.2: the frame check (code); a hold answers the agent and logs `tool_unsent`
        (`reason: "frame_check"`); after `HOLDS` holds the call is still checked, passively —
        what it would hold is logged as `unsent_holds` — and sent (`exhausted`, PR #164 F2)."""

        verdict = await self.frame_check(arguments)
        if self.holds >= HOLDS:  # PR #164 F2: checked passively, sent whatever it finds
            self.state = "exhausted"
            self.log.write({"type": "frames", "ply": self.current_ply, "call": self.next_call_id,
                            "tier": self.tier, "plies": self.current_plies,
                            "state": "exhausted", "unsent_holds": verdict["held"],
                            "uncheckable": verdict["uncheckable"],
                            "ambiguous": verdict.get("ambiguous", []),
                            "search_numbers": verdict["search_numbers"],
                            "version": verdict["version"]})  # fmt: skip
            return None
        line = {"type": "frames", "ply": self.current_ply, "call": self.next_call_id,
                "tier": self.tier, "plies": self.current_plies, "held": verdict["held"], "uncheckable": verdict["uncheckable"],
                "ambiguous": verdict.get("ambiguous", []),
                "search_numbers": verdict["search_numbers"], "version": verdict["version"]}  # fmt: skip
        if not verdict["held"]:
            self.state = "passed"
            self.log.write(line | {"state": self.state})
            return None
        self.holds += 1
        self.log.write(line | {"state": "held"})
        self.log.write({"type": "tool_unsent", "tool_call_id": self.next_call_id,
                        "tool": "submit_commentary", "reason": "frame_check",
                        "phase": self.phase, "current_ply": self.current_ply})  # fmt: skip
        problems = "; ".join(f"문장 {h['sentence']} ({h['rule']}): {h['reply']}"
                             for h in verdict["held"])  # fmt: skip
        text = self.messages["held"].format(problems=problems)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], isError=True)

    def __getattr__(self, item):
        return getattr(self.session, item)


def _parse(text: str) -> dict:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return {}
    for candidate in (match.group(0), match.group(0).replace('\\"', '"')):
        try:
            verdict = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(verdict, dict) and isinstance(verdict.get("pass"), bool):
            return verdict
    return {}


def judge(model, header: str, reply: str, budget: int | None = None,
          system: str | None = None, content: str | None = None,
          cost_left: float | None = None) -> tuple[dict, dict]:  # fmt: skip
    """HS-D §3: one request on the run's model, no tools; the moment's header and the agent's reply
    only (rev. 5: also the checked claims and their records, `content`). An answer that is not the
    JSON asked for is asked again once; still unreadable, it never blocks the moment. `budget`: the
    tokens the run has left (HS review R2): the re-ask is not sent once the first answer used them
    up. `cost_left`: remaining USD threshold (TB-D B5): no retry if the first answer met it."""

    user = content if content is not None else f"{header}\n\n## 해설자의 답\n{reply}"
    messages = [{"role": "system", "content": system or JUDGES[4]},
                {"role": "user", "content": user}]  # fmt: skip
    usage = {"cost": 0.0, "input_tokens": 0, "output_tokens": 0}
    text = ""
    for asked in range(2):
        over_tokens = (
            budget is not None and usage["input_tokens"] + usage["output_tokens"] >= budget
        )
        over_cost = cost_left is not None and (usage.get("cost") or 0.0) >= cost_left
        if asked and (over_tokens or over_cost):
            return {"pass": False, "problems": [], "unreadable": True, "budget": True,
                    "raw": text[:500]}, usage  # fmt: skip
        answer = model.complete(messages, [])
        for key in usage:
            usage[key] += answer.usage.get(key) or 0
        if getattr(answer, "cut", False):  # TB-D C4 (review N4): a cut judge answer is recorded
            usage["cut"] = usage.get("cut", 0) + 1
        text = answer.message.get("content") or ""
        verdict = _parse(text)
        if verdict:
            verdict["problems"] = [str(p) for p in (verdict.get("problems") or [])][:3]
            return verdict, usage
    return {"pass": False, "problems": [], "unreadable": True, "raw": text[:500]}, usage


def last_text(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "assistant" and message.get("content"):
            return message["content"]
    return ""


async def harness_loop(session, model, messages, tools, spec, log, totals, plain_loop, judge_model,
                       moments: list[tuple[int, str]]) -> str:  # fmt: skip
    """The stages over the fixed moments, in game order (HS-D §2). `moments`: (ply, numbered move)."""

    rev = revision_of(spec)
    if rev in PER_MOMENT:
        return await harness_loop_v9(session, model, messages, tools, spec, log, totals,
                                     plain_loop, judge_model, moments)  # fmt: skip
    texts = ALL_MESSAGES[rev]
    gate = Gate(session, Game(spec.pgn), log, spec.game_id)
    gate.messages = texts
    gate.hold_on = HOLD_ON.get(rev, ("contradicts", "unbacked"))

    def count(usage: dict) -> None:
        # HS review F2: the judge's (and LT's sentence check's) tokens count against the run's token
        # bound with the agent's; `judge_*` keep their share apart. The turn bound counts the
        # agent's requests only.
        totals["input_tokens"] += usage["input_tokens"]
        totals["output_tokens"] += usage["output_tokens"]
        totals["cost"] += usage["cost"]
        totals["judge_cost"] = totals.get("judge_cost", 0.0) + usage["cost"]
        totals["judge_tokens"] = (totals.get("judge_tokens", 0) + usage["input_tokens"]
                                  + usage["output_tokens"])  # fmt: skip

    if SENTENCE_SYSTEMS[rev]:

        async def sentence_check(sentences, checked):
            left = spec.bounds.tokens - totals["input_tokens"] - totals["output_tokens"]
            if left <= 0:
                return {"unreadable": True, "budget": True}, {"cost": 0.0, "input_tokens": 0,
                                                              "output_tokens": 0}  # fmt: skip
            verdict, usage = await anyio.to_thread.run_sync(
                check_sentences, judge_model, SENTENCE_SYSTEMS[rev], sentences, checked, left,
                abandon_on_cancel=True,
            )  # fmt: skip
            count(usage)
            return verdict, usage

        gate.sentence_check = sentence_check
    if FRAMES.get(rev):  # AF-D §4: the frame check reads the cited records through `detail`

        async def frame_check(arguments):
            from . import frames

            args = normalized(arguments)
            records = {}
            for ref in sorted(frames.refs_needed(args)):
                records[ref] = await read_record(session, spec.game_id, ref, log,
                                                 gate.next_call_id)  # fmt: skip
            return frames.check(args, records, FRAMES[rev])

        gate.frame_check = frame_check
    sent = 0  # the first request logs the system message and the task (HS-D §4)
    for ply, move in moments:
        gate.current_ply, gate.phase = ply, "facts"
        gate.new_moment()
        messages.append({"role": "user", "content": texts["facts"].format(move=move)})
        how = texts["passed"]
        attempt = 0
        while True:
            log.write({"type": "harness", "stage": "facts", "ply": ply, "attempt": attempt})
            reason = await plain_loop(gate, model, messages, tools, spec, log, totals, {}, sent)
            sent = len(messages)
            if reason != "done":
                return reason
            reply = last_text(messages)
            used = totals["input_tokens"] + totals["output_tokens"]
            if used >= spec.bounds.tokens:  # HS review R2: no judge request past the bound
                return "tokens"
            content, retry = None, "retry"
            if rev >= 5:  # LT-D §5.2: the checker before the judge
                results, problems, checked = await check_claims(
                    session, spec.game_id, claims_of(reply), log
                )
                log.write({"type": "harness", "stage": "check", "ply": ply, "attempt": attempt,
                           "results": results, "problems": problems})  # fmt: skip
                gate.checked = checked
                if problems:
                    verdict = {"pass": False, "problems": problems, "by": "check"}
                    retry = "check"
                else:
                    content = judge_input(move, reply, checked)
            if retry == "retry":
                cost_left = (
                    max(0.0, spec.bounds.cost - totals["cost"])
                    if spec.bounds.cost is not None
                    else None
                )
                verdict, usage = await anyio.to_thread.run_sync(  # abandoned at the bound (N1)
                    judge,
                    judge_model,
                    f"장면: {move}",
                    reply,
                    spec.bounds.tokens - used,
                    JUDGES[rev],
                    content,
                    cost_left,
                    abandon_on_cancel=True,
                )
                count(usage)
                log.write({"type": "judge", "ply": ply, "attempt": attempt, "verdict": verdict,
                           "usage": usage, "reply": reply})  # fmt: skip
            if verdict["pass"] or verdict.get("unreadable"):
                break
            if attempt >= RETRIES:
                how = texts["exhausted"]
                break
            attempt += 1
            problems = "; ".join(verdict.get("problems") or [])
            messages.append(
                {"role": "user", "content": texts[retry].format(move=move, problems=problems)}
            )
        gate.phase, gate.submitted = "submit", False
        messages.append({"role": "user", "content": texts["submit"].format(move=move, how=how)})
        log.write({"type": "harness", "stage": "submit", "ply": ply, "attempts": attempt + 1})
        asks = 0
        while True:  # A2: the step ends with the moment accepted, or after SUBMIT_ASKS re-asks
            reason = await plain_loop(gate, model, messages, tools, spec, log, totals, {}, sent)
            sent = len(messages)
            if reason != "done":
                return reason
            if gate.submitted:
                break
            if asks >= SUBMIT_ASKS:
                log.write({"type": "harness", "stage": "submit_missing", "ply": ply, "asks": asks})
                break
            asks += 1
            log.write({"type": "harness", "stage": "submit_again", "ply": ply, "ask": asks})
            messages.append({"role": "user",
                             "content": texts["unsubmitted"].format(move=move, ply=ply)})  # fmt: skip
        if gate.sentence_check is not None or gate.frame_check is not None:  # the moment's state
            log.write({"type": "harness", "stage": "sentence_state", "ply": ply,
                       "state": gate.state, "holds": gate.holds})  # fmt: skip
    log.write({"type": "harness", "stage": "end", "blocked_submissions": gate.blocked})
    return "done"


# -- TB-D §3: rev. 9, a conversation per moment, the guard, the moment's ends -----------------------


def harness_tools(tools: list[dict]) -> list[dict]:
    """TB-D B2, B3: the tools a rev. 9 harness serves, their schemas without `view`."""

    out = []
    for tool in tools:
        f = tool["function"]
        if f["name"] not in HARNESS_TOOLS:
            continue
        schema = json.loads(json.dumps(f.get("parameters") or {}))
        (schema.get("properties") or {}).pop("view", None)
        if isinstance(schema.get("required"), list) and "view" in schema["required"]:
            schema["required"] = [r for r in schema["required"] if r != "view"]
        out.append({"type": "function", "function": f | {"parameters": schema}})
    return out


def story_plies(accepted: dict[int, list[str]], batch: list[int], reviewed: bool) -> dict:
    """WG-D §2.3: the accepted commentary a tier-1 batch is told. Before rev. 16 only the plies
    before the batch; from rev. 16 (RV-1 P5-2) every accepted ply outside it, so a fixed moment
    inside the batch's range is told too."""

    return {p: s for p, s in accepted.items() if (p not in batch if reviewed else p < batch[0])}


def story_of(accepted: dict[int, list[str]], moves: dict[int, str], keep: int = 4) -> str:
    """TB-D B1: the earlier moments' accepted sentences, prose only; past `keep` moments the older
    ones keep their first sentence."""

    plies = sorted(accepted)
    out = []
    for i, ply in enumerate(plies):
        sentences = accepted[ply]
        if len(plies) - i > keep:
            sentences = sentences[:1]
        out.append(f"{moves.get(ply, ply)}: " + " ".join(sentences))
    return "\n".join(out)


async def harness_loop_v9(session, model, messages, tools, spec, log, totals, plain_loop,
                          judge_model, moments: list[tuple[int, str]]) -> str:  # fmt: skip
    """TB-D §3: rev. 8's stages, each moment in a conversation of its own (B1), behind the guard
    (B4) with one compaction a moment, and moment ends apart from the run's (B7)."""

    from .guard import NOTES_LIMIT, Guard

    rev = revision_of(spec)
    texts = ALL_MESSAGES[rev]
    if rev in NO_OVERVIEW:  # rev. 23: tier 2 is not offered the whole game's overview
        tools = [t for t in tools if t["function"]["name"] != "game_overview"]
    if rev in CONCURRENT:  # rev. 22: the moments' turns and harness calls kept in order (turns.py)
        session = Ordered(session, TurnLock())
    gate = Gate(session, Game(spec.pgn), log, spec.game_id)
    gate.turn_lock = getattr(session, "turn_lock", None)
    gate.end_on_accept = rev in CONCURRENT  # rev. 22: no closing answer after an accepted submit
    gate.messages = texts
    gate.hide_full, gate.cap = True, ANSWER_CAP
    gate.tier2_lean = rev in TIER2_LEAN  # rev. 17: tier 1's rewrites for tier 2
    gate.codes_only = rev in CODES_ONLY
    guard = Guard(log)
    base = [dict(m) for m in messages]  # the system message and the task
    moves = dict(moments)
    ahead: dict = {}  # rev. 22: tier 1's overview and digests, fetched while tier 2 writes

    def count(usage: dict) -> None:
        totals["input_tokens"] += usage["input_tokens"]
        totals["output_tokens"] += usage["output_tokens"]
        totals["cost"] += usage["cost"] or 0.0
        totals["judge_cost"] = totals.get("judge_cost", 0.0) + (usage["cost"] or 0.0)
        totals["judge_tokens"] = (totals.get("judge_tokens", 0) + usage["input_tokens"]
                                  + usage["output_tokens"])  # fmt: skip

    def over_budget() -> bool:
        return totals["input_tokens"] + totals["output_tokens"] >= spec.bounds.tokens or (
            spec.bounds.cost is not None and totals["cost"] >= spec.bounds.cost
        )

    async def run_moment(ply: int, move: str, gate, guard, messages: list[dict],
                         before_writer=None) -> str:
        """One tier-2 moment: facts, checks, judge, then its writer. `next` when the moment
        ends and the run goes on, else the run's reason. Rev. 22: each moment its own gate,
        guard and list; `before_writer` waits for the earlier moments' writers."""

        async def frame_check(arguments):
            from . import frames

            args = normalized(arguments)
            records = {}
            needed = set(frames.refs_needed(args))
            if FRAMES[rev] in frames.CLAIM_VERSIONS:  # v6: F7 reads the cited claims
                needed |= frames.claims_needed(args)
            if FRAMES[rev] in frames.JUDGEMENT_VERSIONS:  # v7: F3 reads direct `j` cites
                needed |= frames.judgements_needed(args)
            for ref in sorted(needed):
                records[ref] = await read_record(session, spec.game_id, ref, log,
                                                 gate.next_call_id)  # fmt: skip
            return frames.check(args, records, FRAMES[rev])

        gate.frame_check = frame_check
        # `facts`: the moment's last facts reply; `passed`: whether the judge passed it (review N1)
        # `quiet`: rev. 22's facts stage, told no story (the moments run at once)
        state = {"sent": 0, "last_runner": None, "facts": None, "passed": False, "ply": None,
                 "quiet": before_writer is not None}  # fmt: skip

        def runner(content: str) -> None:
            messages.append({"role": "user", "content": content})
            state["last_runner"] = content

        def rebuild(extra: list[str]) -> None:
            """B1, B7: the moment's list from its parts, logged once; `sent` is its length (N3)."""

            story = "" if state["quiet"] else story_of(
                {p: s for p, s in gate.accepted.items() if p != state["ply"]}, moves
            )
            parts = [dict(m) for m in base]
            if story:
                parts.append({"role": "user", "content": texts["story"].format(story=story)})
            parts += [{"role": "user", "content": x} for x in extra]
            messages[:] = parts
            state["sent"] = len(messages)

        def offered() -> list[dict]:
            """The tools a request offers: rev. 19's writer has its own, and its compaction must offer
            the same list (the Claude API binds a thinking block to the tools it was made with)."""

            if gate.writer and gate.phase == "submit":
                writer_tools = [x for x in tools if x["function"]["name"] in WRITER_TOOLS]
                return (_codes_only_tools(writer_tools, tier=2, kinds=rev in KINDS) if gate.codes_only
                        else writer_tools)
            return tools

        async def compact() -> str | None:
            """B4.3: notes from the last list within the limit, then the moment's restart. None when
            the moment restarted; otherwise the end (`moment_budget`, `moment_refused`, a run bound)."""

            tools = offered()
            full = list(messages)
            last = max((i for i, m in enumerate(full) if m.get("role") == "assistant"), default=None)
            prefixes = [full] + ([full[:last]] if last is not None else [])
            if guard.last_size > guard.limit(guard.last_how) and last is not None:
                prefixes = [full[:last]]  # the last answer and its tool answers pushed it over
            ask = None
            for prefix in prefixes:  # review F3: the cut prefix is tried when the whole one is over
                trial = prefix + [{"role": "user", "content": texts["compact"]}]
                size, how = await anyio.to_thread.run_sync(guard.size, model, trial, tools, "none",
                                                           abandon_on_cancel=True)  # fmt: skip
                log.write({"type": "compact", "ply": state["ply"], "counted_tokens": size,
                           "how": how, "cut_at": len(prefix) if len(prefix) < len(full) else None})  # fmt: skip
                if size <= guard.limit(how):
                    ask = trial
                    break
            if ask is None:
                return "moment_budget"
            notes = None
            for attempt in range(2):
                if over_budget():  # review N2: the run's bounds hold for compaction too
                    return (
                        "cost"
                        if spec.bounds.cost is not None and totals["cost"] >= spec.bounds.cost
                        else "tokens"
                    )
                log.write(
                    {
                        "type": "request",
                        "stage": "compact",
                        "messages": ask,
                        "tools_offered": len(tools),
                    }
                )  # fmt: skip  review F5
                reply = await anyio.to_thread.run_sync(_complete_none, model, ask, tools,
                                                       abandon_on_cancel=True)  # fmt: skip
                guard.answered(reply.usage, len(ask))
                totals["turns"] += 1
                for k in ("input_tokens", "output_tokens"):
                    totals[k] += reply.usage.get(k) or 0
                totals["cost"] += reply.usage.get("cost") or 0.0
                log.write({"type": "response", "stage": "compact", "message": reply.message,
                           "usage": reply.usage})  # fmt: skip
                text = reply.message.get("content") or ""
                if getattr(reply, "refused", False):
                    return "moment_refused"
                if getattr(reply, "cut", False) or not text:
                    return "moment_budget"
                size_notes, _ = await anyio.to_thread.run_sync(
                    guard.size, model, [{"role": "user", "content": text}], [], None,
                    abandon_on_cancel=True)  # fmt: skip
                if size_notes <= NOTES_LIMIT:
                    notes = text
                    break
                log.write({"type": "notes_long", "ply": state["ply"], "tokens": size_notes})
                if attempt:
                    return "moment_budget"
                kept = {
                    "role": "assistant",
                    "content": text,
                }  # review F2: its blocks sent back as given
                for key in ("blocks", "reasoning", "reasoning_details"):
                    if key in reply.message:
                        kept[key] = reply.message[key]
                ask = ask + [kept, {"role": "user", "content": texts["notes_long"]}]
                size, how = await anyio.to_thread.run_sync(guard.size, model, ask, tools, "none",
                                                           abandon_on_cancel=True)  # fmt: skip
                log.write({"type": "compact", "ply": state["ply"], "counted_tokens": size,
                           "how": how, "ask": "notes_long"})  # fmt: skip
                if size > guard.limit(how):  # review F2: the re-ask is counted like any request
                    return "moment_budget"
            extra = [texts["notes"].format(notes=notes)]
            if state["facts"]:
                key = "passed_facts" if state["passed"] else "last_facts"
                extra.append(texts[key].format(facts=state["facts"]))
            if state["last_runner"]:
                extra.append(state["last_runner"])
            rebuild(extra)
            guard.restarted = True
            log.write({"type": "restart", "ply": state["ply"], "messages": messages})
            return None

        async def step() -> str:
            """The plain loop under the guard; a compaction restarts the moment once (B4.3)."""

            while True:
                reason = await plain_loop(gate, model, messages, offered(), spec, log, totals, {},
                                          state["sent"], guard=guard)  # fmt: skip
                state["sent"] = len(messages)
                if reason != "compact":
                    return reason
                if guard.restarted:
                    return "moment_budget"
                end = await compact()
                if end is not None:
                    return end

        gate.current_ply, gate.phase = ply, "facts"
        gate.new_moment()
        gate.submitted, gate.writer = False, False
        guard.new_moment()
        state.update(ply=ply, facts=None, passed=False, last_runner=None)
        rebuild([])
        log.write({"type": "moment_start", "ply": ply, "messages": messages})
        runner(texts["facts"].format(move=move))
        how = texts["passed"]
        attempt = 0
        reason = None
        while True:
            log.write({"type": "harness", "stage": "facts", "ply": ply, "attempt": attempt})
            reason = await step()
            if reason != "done":
                break
            reply = last_text(messages)
            if over_budget():
                reason = (
                    "cost"
                    if spec.bounds.cost is not None and totals["cost"] >= spec.bounds.cost
                    else "tokens"
                )
                break
            if gate.codes_only:
                results, problems, checked = await check_claims(
                    session,
                    spec.game_id,
                    claims_of(reply),
                    log,
                    names=gate.moment_names,
                )
            else:
                results, problems, checked = await check_claims(
                    session, spec.game_id, claims_of(reply), log
                )
            log.write({"type": "harness", "stage": "check", "ply": ply, "attempt": attempt,
                       "results": results, "problems": problems})  # fmt: skip
            gate.checked = checked
            retry = "retry"
            if problems:
                verdict = {"pass": False, "problems": problems, "by": "check"}
                retry = "check"
            else:
                cost_left = (
                    max(0.0, spec.bounds.cost - totals["cost"])
                    if spec.bounds.cost is not None
                    else None
                )
                verdict, usage = await anyio.to_thread.run_sync(
                    judge, judge_model, f"장면: {move}", reply, None, JUDGES[rev],
                    judge_input(move, reply, checked), cost_left,
                    abandon_on_cancel=True)  # fmt: skip
                count(usage)
                log.write({"type": "judge", "ply": ply, "attempt": attempt, "verdict": verdict,
                           "usage": usage, "reply": reply})  # fmt: skip
            state["facts"] = reply
            if verdict["pass"] or verdict.get("unreadable"):
                state["passed"] = bool(verdict["pass"])  # review N1: unreadable is not passed
                break
            if attempt >= RETRIES:
                how = texts["exhausted"]
                break
            attempt += 1
            runner(
                texts[retry].format(move=move, problems="; ".join(verdict.get("problems") or []))
            )
        if reason in MOMENT_ENDS:
            log.write({"type": "harness", "stage": "moment_end", "ply": ply, "reason": reason,
                       "at": "facts"})  # fmt: skip
            return "next"
        if reason != "done":
            return reason
        if before_writer is not None:  # rev. 22: the writers in the moments' order, told the story
            await before_writer()
            state["quiet"] = False
        gate.phase, gate.submitted = "submit", False
        if rev in WRITER:  # rev. 19: a conversation of its own, the facts answer and the checks
            gate.writer = True
            # the trial (2026-11-15): without the moment's `ply` answer the writer had no judgement
            # handle for the subject's proposition, and 4 of 6 moments went unsubmitted
            digest = await _call_text(session, spec.game_id, "ply", {"ply": ply}, log)
            gate._learn("ply", {"ply": ply}, digest or "")
            citable_items: list[dict] = []
            if gate.codes_only:
                if gate.checked:
                    gate._learn_refs(json.dumps(gate.checked, ensure_ascii=False))
                if gate.line_materials:
                    gate._learn_refs(json.dumps(list(gate.line_materials.values())))
                if gate.citable_facts:
                    gate._learn_refs(json.dumps(list(gate.citable_facts)))
                    for b_ref, meta in gate.citable_facts.items():
                        b_kind, b_item = await read_record(session, spec.game_id, b_ref, log)
                        if (
                            b_kind == "board_item"
                            and isinstance(b_item, dict)
                            and b_item.get("propositions")
                        ):
                            citable_items.append(
                                {
                                    "ref": b_ref,
                                    "label": meta.get("label") or b_item.get("label"),
                                    "from_root": meta.get("from_root"),
                                    "ply": meta.get("ply"),
                                    "position": _position_tag(
                                        meta.get("from_root"), gate.game, meta.get("ply")
                                    ),
                                    "propositions": b_item["propositions"],
                                }
                            )
            rebuild([])
            checked_text = (
                render_checked(
                    gate.checked,
                    codes_only=True,
                    square_refs=gate.square_refs,
                    ref_positions=gate.ref_positions,
                    line_materials=gate.line_materials,
                    citable_facts=citable_items,
                    score_roots=gate.score_roots,
                    game=gate.game,
                )
                if gate.codes_only
                else render_checked(gate.checked)
            )
            runner(
                texts["write"].format(
                    move=move,
                    how=how,
                    facts=state["facts"] or "",
                    checked=checked_text,
                    digest=digest or "(없음)",
                )
            )
            log.write({"type": "writer_start", "ply": ply, "messages": messages})
        else:
            runner(texts["submit"].format(move=move, how=how))
        log.write({"type": "harness", "stage": "submit", "ply": ply, "attempts": attempt + 1})
        asks = 0
        while True:
            reason = await step()
            if reason != "done":
                break
            if gate.submitted:
                break
            if asks >= SUBMIT_ASKS:
                log.write({"type": "harness", "stage": "submit_missing", "ply": ply, "asks": asks})
                break
            asks += 1
            log.write({"type": "harness", "stage": "submit_again", "ply": ply, "ask": asks})
            runner(texts["unsubmitted"].format(move=move, ply=ply))
        log.write({"type": "harness", "stage": "sentence_state", "ply": ply,
                   "state": gate.state, "holds": gate.holds})  # fmt: skip
        if reason in MOMENT_ENDS:
            log.write({"type": "harness", "stage": "moment_end", "ply": ply, "reason": reason,
                       "at": "submit"})  # fmt: skip
            return "next"
        if reason != "done":
            return reason
        log.write({"type": "harness", "stage": "moment_end", "ply": ply,
                   "reason": "submitted" if gate.submitted else "unsubmitted"})  # fmt: skip
        return "next"

    if rev not in CONCURRENT:
        for ply, move in moments:
            reason = await run_moment(ply, move, gate, guard, messages)
            if reason != "next":
                return reason
    else:
        reason = await concurrent_moments(moments, gate, run_moment, base, log, ahead)
        if reason != "next":
            return reason
    if rev in TIERED:  # WG-D: tier 1's batches, then tier 0
        reason = await whole_game(session, model, tools, spec, log, totals, plain_loop, gate, guard,
                                  texts, over_budget, ahead)  # fmt: skip
        if reason != "done":
            return reason
    log.write({"type": "harness", "stage": "end", "blocked_submissions": gate.blocked})
    return "done"


async def concurrent_moments(moments: list[tuple[int, str]], gate, run_moment, base: list[dict],
                             log, ahead: dict) -> str:  # fmt: skip
    """Rev. 22: tier 2's moments at once, at most `CONCURRENT_MOMENTS`, each with a gate of its own
    (`Gate.fork`), its guard and its list. A moment's writer waits until the moment before it has
    ended, so the writers run in order and each is told the moments accepted before it. Once every
    moment has passed its facts stage, tier 1's overview and digests are fetched (`tier1_ahead`).
    `next`, or the reason of the first moment (in order) that ended the run."""

    from .guard import Guard

    count = len(moments)
    facts_done = [anyio.Event() for _ in range(count)]
    written = [anyio.Event() for _ in range(count)]
    ends: dict[int, str] = {}
    forks: list = []
    limiter = anyio.CapacityLimiter(CONCURRENT_MOMENTS)

    async def one(index: int, ply: int, move: str) -> None:
        own = gate.fork()
        forks.append(own)

        async def before_writer() -> None:
            facts_done[index].set()
            if index:
                await written[index - 1].wait()

        try:
            async with limiter:
                ends[index] = await run_moment(ply, move, own, Guard(log),
                                               [dict(m) for m in base], before_writer)  # fmt: skip
        finally:
            facts_done[index].set()
            written[index].set()

    async def prefetch() -> None:
        for event in facts_done:
            await event.wait()
        try:
            ahead.update(await tier1_ahead(gate.session, gate.game_id, gate.game,
                                           [p for p, _ in moments], log))  # fmt: skip
        except Exception as error:  # noqa: BLE001 - tier 1 then fetches them itself
            log.write({"type": "tier1_ahead_failed", "error": str(error)[:300]})

    async with anyio.create_task_group() as group:
        for index, (ply, move) in enumerate(moments):
            group.start_soon(one, index, ply, move)
        group.start_soon(prefetch)
    gate.blocked += sum(own.blocked for own in forks)
    for index in range(count):
        if ends.get(index, "next") != "next":
            return ends[index]
    return "next"


async def tier1_ahead(session, game_id: str, game, moments: list[int], log) -> dict:
    """Rev. 22: what tier 1 reads first (every ply's overview line, each tier-1 ply's `ply`
    digest), fetched ahead as the same harness calls."""

    from . import tiers as tiering

    lines = await overview_lines(session, game_id, len(list(game.uci)), log)
    if not lines:
        return {}
    tier_of = tiering.tiers_of(lines, list(moments))
    digests = {}
    for ply in sorted(p for p, t in tier_of.items() if t == 1):
        digests[ply] = await _call_text(session, game_id, "ply", {"ply": ply}, log)
    return {"lines": lines, "digests": digests}


async def _call_text(session, game_id: str, tool: str, arguments: dict, log) -> str | None:
    """The harness's own call (`harness_call`, logged so the run checker pairs it)."""

    async with held(session):  # rev. 22: the line and its call together (turns.py)
        log.write({"type": "harness_call", "tool": tool} | {k: v for k, v in arguments.items()
                                                             if k != "game"})  # fmt: skip
        result = await session.call_tool(tool, {"game": game_id} | arguments)
    if getattr(result, "isError", False):
        return None
    return "\n".join(getattr(c, "text", "") for c in (result.content or [])
                     if getattr(c, "type", None) == "text")  # fmt: skip


async def overview_lines(session, game_id: str, plies: int, log) -> list[dict]:
    """WG-D §1: every ply's `game_overview` line, in ranges of `LINES_LIMIT`."""

    out = []
    for start in range(1, plies + 1, 200):
        text = await _call_text(session, game_id, "game_overview",
                                {"plies": f"{start}-{min(start + 199, plies)}"}, log)  # fmt: skip
        answer = json.loads(text) if text else {}
        out += [x for x in answer.get("lines") or [] if isinstance(x, dict) and "ply" in x]
    return out


def _totals_since(totals: dict, before: dict) -> dict:
    keys = ("turns", "tool_calls", "input_tokens", "output_tokens", "cost")
    return {k: round(totals.get(k, 0) - before.get(k, 0), 6) for k in keys}


def _material_line_record(m_item: dict, line_item: dict) -> dict:
    """Slice a cited line record to a `material` handle's `[from, to]` segment for Tier 0 checks."""

    m_from, m_to = m_item.get("from"), m_item.get("to")
    start = line_item.get("start") if isinstance(line_item.get("start"), dict) else None
    end = line_item.get("end") if isinstance(line_item.get("end"), dict) else None
    if (
        start is not None
        and isinstance(start.get("from_root"), list)
        and end is not None
        and isinstance(end.get("from_root"), list)
    ):
        root = list(start["from_root"])
        end_path = list(end["from_root"])
        moves = end_path[len(root) :]
        if (
            end_path[: len(root)] == root
            and isinstance(m_from, int)
            and not isinstance(m_from, bool)
            and isinstance(m_to, int)
            and not isinstance(m_to, bool)
        ):
            if 0 <= m_from <= m_to <= len(moves):
                return {
                    "start": {"from_root": root + moves[:m_from]},
                    "end": {"from_root": root + moves[:m_to]},
                }
            return {}
    if (
        isinstance(line_item.get("pv"), list)
        and isinstance(m_from, int)
        and not isinstance(m_from, bool)
        and isinstance(m_to, int)
        and not isinstance(m_to, bool)
    ):
        pv = line_item["pv"]
        if m_from == 0 and 0 <= m_to <= len(pv):
            return {**line_item, "pv": pv[:m_to]}
        return {}
    return line_item


async def whole_game(session, model, tools, spec, log, totals, plain_loop, gate, guard, texts,
                     over_budget, ahead: dict | None = None) -> str:  # fmt: skip
    """WG-D §1–§4: the tiers from `game_overview`, tier 1 a batch a conversation (§2), tier 0's
    followed-line sentence (§3), the `tiers` line (§4), written however the run ends. The run's
    reason, or `done`."""

    from dataclasses import replace

    from . import tiers as tiering
    from .guard import Guard

    after_tier2 = dict(totals)
    game = Game(spec.pgn)
    ucis = list(game.uci)
    sans = numbered_sans(spec.pgn)
    ahead = ahead or {}
    lines = ahead.get("lines") or await overview_lines(session, spec.game_id, len(ucis), log)
    tier_of = tiering.tiers_of(lines, list(spec.moments))
    tier1 = sorted(p for p, t in tier_of.items() if t == 1)
    sampled = tiering.sample(lines, tier_of)
    rev = revision_of(spec)
    tier_tools = [x for x in tools if x["function"]["name"] in TIER1_TOOLS]
    if rev in CODES_ONLY:
        tier_tools = _codes_only_tools(tier_tools, tier=1, kinds=rev in KINDS)
    system = (PROMPTS / f"{TIER1_GUIDES[rev]}.md").read_text(encoding="utf-8")
    gate.strip_handles = gate.end_when_all = rev in LEAN_TIER1
    gate.short_refs = {} if rev in SHORT_HANDLES else None
    gate.sources = {} if rev in COMPLETE_CITES else None
    gate.reviewed = rev in REVIEWED
    gate.codes_only = rev in CODES_ONLY
    log.write({"type": "tiers_plan", "tier1": tier1, "sample": sampled,
               "counts": {str(k): sum(1 for t in tier_of.values() if t == k) for k in (0, 1, 2)}})  # fmt: skip
    ends: dict[str, str] = {}
    notes: list[dict] = []
    marks = {"after_tier1": None}

    def summary(reason: str) -> None:
        """§4: the `tiers` line, also when the run ends inside tier 1 (review, slice 4 F2)."""

        after_tier1 = marks["after_tier1"] or dict(totals)
        for ply in tier1:
            ends.setdefault(str(ply), "not_run")
        log.write({"type": "tiers", "reason": reason, "tier1": tier1, "sample": sampled,
                   "ends": ends, "tier0_sentences": len(notes),
                   "coverage": {"plies": len(ucis),
                                "tier2": sum(1 for p, t in tier_of.items() if t == 2 and p in gate.accepted),
                                "tier1": sum(1 for p in tier1 if p in gate.accepted),
                                "tier1_asked": len(tier1), "tier0_sentences": len(notes)},
                   "totals": {"tier2": _totals_since(after_tier2, {}),
                              "tier1": _totals_since(after_tier1, after_tier2),
                              "tier0": _totals_since(totals, after_tier1)}})  # fmt: skip

    try:
        reason = await _tier_one(session, model, spec, log, totals, plain_loop, gate, texts,
                                 over_budget, tiering.batches(tier1), tier_tools, system, sans,
                                 ends, Guard(log), replace, ahead.get("digests"))  # fmt: skip
    except BaseException as error:  # RV-1 P5-3: a timeout or a cancel still writes the line
        summary(type(error).__name__)
        raise
    gate.current_plies, gate.tier = None, 2
    if reason != "done":
        summary(reason)
        return reason
    marks["after_tier1"] = dict(totals)
    for ply in sorted(gate.accepted):
        records = []
        for ref in gate.cited.get(ply, []):
            short_ref = ref.split(":", 1)[0]
            if ref[:1] in ("x", "s"):
                _kind, item = await read_record(session, spec.game_id, short_ref, log)
                if isinstance(item, dict):
                    records.append((ref, item))
            elif ref[:1] == "m":
                _mkind, m_item = await read_record(session, spec.game_id, short_ref, log)
                if isinstance(m_item, dict) and isinstance(m_item.get("line"), str):
                    _lkind, line_item = await read_record(
                        session, spec.game_id, m_item["line"], log
                    )
                    if isinstance(line_item, dict):
                        records.append((ref, _material_line_record(m_item, line_item)))
        note = tiering.followed_sentence(ucis, sans, ply, tier_of, records,
                                         strict=gate.reviewed)  # fmt: skip
        if note is not None and all(n["ply"] != note["ply"] for n in notes):
            notes.append(note)
            log.write({"type": "tier0", **note})
    summary("done")
    return "done"


async def _tier_one(session, model, spec, log, totals, plain_loop, gate, texts, over_budget,
                    queue, tier_tools, system, sans, ends, guard, replace,
                    fetched: dict[int, str | None] | None = None) -> str:  # fmt: skip
    """WG-D §2: each batch one conversation; `done`, or the reason that ends the run."""

    from . import tiers as tiering

    digests: dict[int, str] = {}  # a halved batch does not fetch its digests again (review)
    while queue:
        batch = queue.pop(0)
        if over_budget():
            return ("cost" if spec.bounds.cost is not None and totals["cost"] >= spec.bounds.cost
                    else "tokens")  # fmt: skip
        for ply in batch:
            if ply not in digests:
                if fetched and ply in fetched:  # rev. 22: fetched while tier 2 wrote
                    text = fetched[ply]
                else:
                    text = await _call_text(session, spec.game_id, "ply", {"ply": ply}, log)
                if gate.short_refs is not None:
                    gate.short_refs[ply] = short_names(text or "")
                if gate.sources is not None:
                    gate.sources[ply] = digest_sources(text or "")
                if gate.codes_only:
                    j_ref = digest_judgement(text or "")
                    if j_ref is not None:
                        gate.ply_judgements[ply] = j_ref
                digests[ply] = texts["tier1_digest"].format(move=sans[ply - 1], ply=ply,
                                                            digest=text or "(없음)")  # fmt: skip
        story = story_of(story_plies(gate.accepted, batch, gate.reviewed),
                         {p: sans[p - 1] for p in gate.accepted})  # fmt: skip
        first = [texts["tier1_task"].format(count=len(batch), game_id=spec.game_id,
                                            moves=", ".join(f"{sans[p - 1]} (ply {p})" for p in batch))]  # fmt: skip
        if story:
            first.append(texts["tier1_story"].format(story=story))
        first += [digests[p] for p in batch]
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": "\n\n".join(first)}]  # fmt: skip
        guard.new_moment()  # review: the split's count never reuses the last batch's usage
        size, how = await anyio.to_thread.run_sync(guard.size, model, messages, tier_tools, None,
                                                   abandon_on_cancel=True)  # fmt: skip
        if size > TIER1_FIRST and len(batch) > 1:
            log.write({"type": "batch_split", "plies": batch, "counted_tokens": size, "how": how})
            queue[:0] = tiering.halves(batch)
            continue
        gate.new_moment()
        gate.current_ply, gate.current_plies, gate.tier = None, batch, 1
        gate.phase, gate.submitted = "submit", False
        guard.restarted = True  # WG-D §2: no compaction in a batch; over the limit it ends
        log.write({"type": "batch_start", "tier": 1, "plies": batch, "counted_tokens": size,
                   "how": how, "messages": messages})  # fmt: skip
        bound = replace(spec, bounds=replace(spec.bounds,
                                             turns=min(spec.bounds.turns, totals["turns"] + TIER1_TURNS)))  # fmt: skip
        sent, asks = 0, 0
        while True:
            reason = await plain_loop(gate, model, messages, tier_tools, bound, log, totals, {}, sent,
                                      guard=guard)  # fmt: skip
            sent = len(messages)
            if reason == "turns" and totals["turns"] < spec.bounds.turns:
                reason = "batch_turns"
            if reason != "done" or gate.submitted:
                break
            if asks >= TIER1_ASKS:
                reason = "unsubmitted"
                break
            asks += 1
            messages.append({"role": "user",
                             "content": texts["tier1_unsubmitted"].format(ply=gate._shown_plies())})  # fmt: skip
        got = [p for p in batch if p in gate.accepted]
        end = "submitted" if got else (reason if reason != "done" else "unsubmitted")
        for ply in batch:
            ends[str(ply)] = "submitted" if ply in got else ("left_out" if got else end)
        log.write({"type": "batch_end", "tier": 1, "plies": batch, "accepted": got,
                   "reason": reason, "state": gate.state, "holds": gate.holds})  # fmt: skip
        if reason not in ("done", "batch_turns", "unsubmitted", *MOMENT_ENDS):
            return reason
    return "done"


def numbered_sans(pgn: str) -> list[str]:
    """Every ply's numbered SAN (`14...Qb3`), in order from the game's starting position."""

    game = chess.pgn.read_game(io.StringIO(pgn))
    board = game.board()
    out = []
    for move in game.mainline_moves():
        side = "." if board.turn == chess.WHITE else "..."
        out.append(f"{board.fullmove_number}{side}{board.san(move)}")
        board.push(move)
    return out


def _complete_none(model, messages, tools):
    """B4.3: the compaction request, tools sent (the cached prefix holds) with `tool_choice` none."""

    import inspect

    if "tool_choice" in inspect.signature(model.complete).parameters:  # review N2: no catch-all
        return model.complete(messages, tools, tool_choice="none")
    return model.complete(messages, tools)
