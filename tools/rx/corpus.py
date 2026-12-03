"""The human commentary corpus (`commentary-research/`, git-ignored): its lines measured, and its
games made a measurement set.

    python -m tools.rx.corpus lines  [--corpus DIR] [--depth 12] [--out FILE]
    python -m tools.rx.corpus select [--corpus DIR] [--games 8] [--per-study 2] [--categories ...]
    python -m tools.rx.corpus import NAME ... [--corpus DIR] [--pgns DIR]
    python -m tools.rx.corpus hints   (after `python -m tools.rx manifest --sets corpus`)

The corpus is public Lichess studies: `extracted/comments.jsonl` (a record a commented move: study,
category, chapter, ply, the move, the FENs, the comment, its variations, the clean PGN) and
`clean_pgn/` (each game's moves without comments). Its text is its authors': nothing here copies a
comment into the repository. `lines` writes per variation only what it measured (no text), `import`
writes a game's moves under neutral headers, and the comments a reviewer reads while writing a
moment's key causes go to `RX_DATA/corpus/hints/`, outside the repository.

`lines`: every variation a human attached to a game move is played out from the move's position (a
Lichess variation is an alternative to the move it hangs on) and classed:
- `alternative` (its first move is not the game's) is `better`, `worse` or `similar` for the mover
  against the game's move by the engine at `--depth` (50 cp apart), and ranked among the engine's
  first five (`top1`, `top5`, `outside`): what the digest's best and other lines can already hold;
- `continuation` (its first move is the game's): where it leaves the game, and whose move that is
  (`reply` when the opponent's: "had they taken…");
and measured: plies, captures, checks, a mate at its end, the mover's material over it.

`select` proposes games for the `corpus` set: standard start, 40–200 plies, at least four commented
game moves, one game a digest of moves, at most `--per-study` a study, the most commented first;
amateur games by default (`en_player_annotated`, `ko_game_analysis`), since a model may remember a
famous master game and its notes. `import` writes the chosen games to the set's PGN directory under
the names `manifest.CORPUS` lists, and their hints. `hints` prints each fixed moment of the built set
with the humans' comments on it and beside it, for the reviewer writing its key causes.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import io
import json
import re
import sys
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from .manifest import RX_DATA, uci_digest
from .run import REPO

CORPUS = REPO / "commentary-research"
HINTS = RX_DATA / "corpus" / "hints"
PGNS = RX_DATA / "sets"
AMATEUR = ("en_player_annotated", "ko_game_analysis")
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
APART = (
    50  # centipawns: an alternative this much better or worse for the mover than the game's move
)
MATE = 10_000
LIMIT_SECONDS = 30  # an engine call's time at most, whatever the depth

_BRACES = re.compile(r"\{[^}]*\}")
_NUMBER = re.compile(r"^\d+\.(\.\.)?")
_NAG = re.compile(r"^\$\d+$")


def records(corpus: Path = CORPUS) -> list[dict]:
    path = corpus / "extracted" / "comments.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def game_moves(corpus: Path, clean_pgn: str) -> list[chess.Move]:
    game = chess.pgn.read_game(io.StringIO((corpus / clean_pgn).read_text(encoding="utf-8")))
    return list(game.mainline_moves())


def strip_parens(text: str) -> str:
    """The variation's main line: comments, nested variations and annotation glyphs dropped."""

    text = _BRACES.sub(" ", text)
    out, depth = [], 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def parse_line(fen: str, text: str) -> list[chess.Move]:
    """The variation's moves from `fen`, up to its first token that is not a legal move."""

    board = chess.Board(fen)
    moves = []
    for token in strip_parens(text).split():
        token = _NUMBER.sub("", token).rstrip("!?")
        if not token or _NAG.match(token) or token in ("1-0", "0-1", "1/2-1/2", "*"):
            continue
        try:
            move = board.parse_san(token)
        except ValueError:
            break
        moves.append(move)
        board.push(move)
    return moves


def material(board: chess.Board, side: chess.Color) -> int:
    return sum(VALUES.get(p.piece_type, 0) * (1 if p.color == side else -1)
               for p in board.piece_map().values())  # fmt: skip


def measure(fen: str, moves: list[chess.Move]) -> dict:
    board = chess.Board(fen)
    mover = board.turn
    start = material(board, mover)
    captures = checks = 0
    for move in moves:
        captures += board.is_capture(move)
        board.push(move)
        checks += board.is_check()
    return {"plies": len(moves), "captures": captures, "checks": checks,
            "mate": board.is_checkmate(), "material": material(board, mover) - start}  # fmt: skip


def _cp(score, mover: chess.Color) -> int:
    return score.pov(mover).score(mate_score=MATE)


def classify(
    rec: dict, moves: list[chess.Move], game: list[chess.Move], engine, depth: int
) -> dict:
    """One variation's class (module docstring) and measures."""

    board = chess.Board(rec["fen_before"])
    mover = board.turn
    ply = rec["ply"]
    played = game[ply - 1]
    out = {"study": rec["study_id"], "category": rec["category"], "chapter": rec["chapter"],
           "ply": ply} | measure(rec["fen_before"], moves)  # fmt: skip
    if moves[0] != played:
        top = engine.analyse(board, chess.engine.Limit(depth=depth, time=LIMIT_SECONDS), multipv=5)
        ranked = [info["pv"][0] for info in top if info.get("pv")]
        after = {}
        for move in (played, moves[0]):
            board.push(move)
            info = engine.analyse(board, chess.engine.Limit(depth=depth, time=LIMIT_SECONDS))
            after[move] = _cp(info["score"], mover)
            board.pop()
        gap = after[moves[0]] - after[played]
        out |= {"kind": "alternative",
                "against_game": "better" if gap >= APART else "worse" if gap <= -APART else "similar",
                "rank": "top1" if ranked[:1] == [moves[0]] else "top5" if moves[0] in ranked
                else "outside", "gap_cp": gap}  # fmt: skip
        return out
    leave = next((i for i, m in enumerate(moves) if ply - 1 + i >= len(game) or game[ply - 1 + i] != m),
                 None)  # fmt: skip
    out |= {"kind": "continuation", "leaves_at": leave,
            "leaver": None if leave is None else "reply" if leave % 2 else "mover"}  # fmt: skip
    return out


def lines(corpus: Path, depth: int, engine_path: str, out: Path, progress=sys.stderr) -> list[dict]:
    """Every variation classed into `out`, a line each as it is made; a variation already in `out`
    (by study, chapter, ply and its index) is kept, so a stopped run resumes."""

    done = {}
    if out.exists():
        for raw in out.read_text(encoding="utf-8").splitlines():
            row = json.loads(raw)
            done[(row["study"], row["chapter"], row["ply"], row.get("index", 0))] = row
    todo = []
    games: dict[str, list[chess.Move]] = {}
    for rec in records(corpus):
        if not rec.get("variations") or not rec.get("clean_pgn") or rec.get("has_custom_fen") \
                or not rec.get("ply") or not rec.get("fen_before"):  # fmt: skip
            continue
        game = games.setdefault(rec["clean_pgn"], game_moves(corpus, rec["clean_pgn"]))
        if rec["ply"] > len(game) or chess.Board(rec["fen_before"]).fen() != _fen_at(
            game, rec["ply"]
        ):
            continue  # the record's position is not the clean game's (a chapter's own start)
        for index, text in enumerate(rec["variations"]):
            moves = parse_line(rec["fen_before"], text)
            if moves:
                todo.append((rec, index, moves, game))
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    try:
        with out.open("a", encoding="utf-8") as sink:
            for n, (rec, index, moves, game) in enumerate(todo, 1):
                key = (rec["study_id"], rec["chapter"], rec["ply"], index)
                row = done.get(key)
                if row is None:
                    row = classify(rec, moves, game, engine, depth) | {"index": index}
                    sink.write(json.dumps(row) + "\n")
                    sink.flush()
                rows.append(row)
                if n % 50 == 0 or n == len(todo):
                    print(f"{n}/{len(todo)}", file=progress, flush=True)
    finally:
        engine.quit()
    return rows


def _fen_at(game: list[chess.Move], ply: int) -> str:
    board = chess.Board()
    for move in game[: ply - 1]:
        board.push(move)
    return board.fen()


def summary(rows: list[dict]) -> dict:
    """The aggregates the design reads: classes, ranks, lengths, forcing content."""

    def share(part: int, whole: int) -> str:
        return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "0"

    alt = [r for r in rows if r["kind"] == "alternative"]
    cont = [r for r in rows if r["kind"] == "continuation"]
    out = {
        "variations": len(rows),
        "moves_commented": len({(r["study"], r["chapter"], r["ply"]) for r in rows}),
        "alternative": share(len(alt), len(rows)),
        "continuation": share(len(cont), len(rows)),
    }
    for cls in ("better", "worse", "similar"):
        part = [r for r in alt if r["against_game"] == cls]
        out[f"alternative_{cls}"] = share(len(part), len(alt))
        out[f"alternative_{cls}_rank"] = dict(collections.Counter(r["rank"] for r in part))
    out["continuation_leaver"] = dict(collections.Counter(str(r["leaver"]) for r in cont))
    lengths = sorted(r["plies"] for r in rows)
    out["plies_median"] = lengths[len(lengths) // 2] if lengths else None
    out["plies_over_8"] = share(sum(1 for n in lengths if n > 8), len(lengths))
    out["with_capture"] = share(sum(1 for r in rows if r["captures"]), len(rows))
    out["ends_in_mate"] = share(sum(1 for r in rows if r["mate"]), len(rows))
    out["material_changes"] = share(sum(1 for r in rows if r["material"]), len(rows))
    out["by_category"] = dict(collections.Counter(r["category"] for r in rows))
    return out


# -- the corpus set ----------------------------------------------------------------------------


def corpus_name(clean_pgn: str) -> str:
    """`clean_pgn/0inuluDy_ch05.pgn` → `c-0inuluDy-ch05`."""

    return "c-" + Path(clean_pgn).stem.replace("_", "-")


def candidates(corpus: Path, categories=AMATEUR, min_plies: int = 40, max_plies: int = 200,
               min_comments: int = 4) -> list[dict]:  # fmt: skip
    """The games `select` may choose, most commented first (module docstring)."""

    by_game = collections.defaultdict(list)
    for rec in records(corpus):
        if rec.get("clean_pgn") and rec["category"] in categories and rec.get("ply") \
                and not rec.get("has_custom_fen") and (rec.get("comment") or rec.get("variations")):  # fmt: skip
            by_game[rec["clean_pgn"]].append(rec)
    seen, out = set(), []
    for clean, recs in by_game.items():
        pgn = (corpus / clean).read_text(encoding="utf-8")
        game = chess.pgn.read_game(io.StringIO(pgn))
        plies = len(list(game.mainline_moves()))
        commented = len({r["ply"] for r in recs})
        digest = uci_digest(pgn)
        if not min_plies <= plies <= max_plies or commented < min_comments or digest in seen:
            continue
        seen.add(digest)
        out.append({"name": corpus_name(clean), "clean_pgn": clean, "study": recs[0]["study_id"],
                    "category": recs[0]["category"], "plies": plies, "commented": commented,
                    "owner": owner_of(game.headers)})  # fmt: skip
    out.sort(key=lambda c: (-c["commented"], c["name"]))
    return out


def owner_of(headers) -> str | None:
    """The annotating player's side, when the study names its annotator as one of the players."""

    annotator = (headers.get("Annotator") or "").rstrip("/").rsplit("/", 1)[-1].lower()
    for side in ("White", "Black"):
        if annotator and (headers.get(side) or "").lower() == annotator:
            return side.lower()
    return None


def select(cands: list[dict], games: int, per_study: int) -> list[dict]:
    chosen, per = [], collections.Counter()
    for c in cands:
        if per[c["study"]] < per_study:
            chosen.append(c)
            per[c["study"]] += 1
        if len(chosen) == games:
            break
    return chosen


def neutral_pgn(pgn: str) -> str:
    """The game's moves under headers that name no one (the agent reads the PGN)."""

    game = chess.pgn.read_game(io.StringIO(pgn))
    out = chess.pgn.Game()
    out.headers.clear()
    for key, value in (("Event", "corpus"), ("White", "White"), ("Black", "Black"),
                       ("Result", game.headers.get("Result", "*"))):  # fmt: skip
        out.headers[key] = value
    node = out
    for move in game.mainline_moves():
        node = node.add_variation(move)
    return str(out.accept(chess.pgn.StringExporter(headers=True, variations=False,
                                                   comments=False))) + "\n"  # fmt: skip


def import_games(names: list[str], corpus: Path, pgns: Path, hints: Path = HINTS) -> list[dict]:
    """Each named game's neutral PGN into `pgns/<name>.pgn` and its comments into
    `hints/<name>.json` (by ply, outside the repository); the manifest entries' fields."""

    by_name = {
        corpus_name(r["clean_pgn"]): r["clean_pgn"] for r in records(corpus) if r.get("clean_pgn")
    }
    pgns.mkdir(parents=True, exist_ok=True)
    hints.mkdir(parents=True, exist_ok=True)
    out = []
    for name in names:
        if name not in by_name:
            raise SystemExit(f"{name}: no such game in {corpus}")
        clean = by_name[name]
        source = (corpus / clean).read_text(encoding="utf-8")
        pgn = neutral_pgn(source)
        if uci_digest(pgn) != uci_digest(source):
            raise RuntimeError(f"{name}: the neutral PGN's moves are not the game's")
        (pgns / f"{name}.pgn").write_text(pgn, encoding="utf-8")
        comments = [{"ply": r["ply"], "move": r["move_san"], "comment": r.get("comment"),
                     "variations": r.get("variations") or []}
                    for r in records(corpus) if r.get("clean_pgn") == clean]  # fmt: skip
        source_sha = hashlib.sha256(source.encode()).hexdigest()
        (hints / f"{name}.json").write_text(json.dumps(
            {"name": name, "clean_pgn": clean, "source_sha256": source_sha,
             "comments": sorted(comments, key=lambda c: c["ply"])}, ensure_ascii=False, indent=1),
            encoding="utf-8")  # fmt: skip
        out.append({"name": name, "uci_sha256": uci_digest(pgn)})
    return out


def moment_hints(entries: list[dict], hints: Path = HINTS, near: int = 1) -> list[dict]:
    """Each fixed moment of the corpus set with the humans' comments on its ply and the plies
    `near` it: what the reviewer reads beside the reference while writing its key causes. The
    humans' notes are a lead, never a key cause: a key cause is stated by the reference's lines."""

    out = []
    for entry in entries:
        path = hints / f"{entry['name']}.json"
        comments = json.loads(path.read_text(encoding="utf-8"))["comments"] if path.exists() else []
        for ply in entry.get("moments") or []:
            close = [c for c in comments if abs(c["ply"] - ply) <= near]
            out.append({"game": entry["name"], "ply": ply, "commented": any(c["ply"] == ply for c in close),
                        "comments": close})  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.rx.corpus")
    sub = parser.add_subparsers(dest="command", required=True)
    li = sub.add_parser("lines", help="the humans' variations classed and measured")
    li.add_argument("--corpus", type=Path, default=CORPUS)
    li.add_argument("--depth", type=int, default=12)  # the digest's depth
    li.add_argument("--out", type=Path, default=RX_DATA / "corpus" / "lines.jsonl")
    se = sub.add_parser("select", help="propose the corpus set's games")
    se.add_argument("--corpus", type=Path, default=CORPUS)
    se.add_argument("--games", type=int, default=8)
    se.add_argument("--per-study", type=int, default=2)
    se.add_argument("--categories", nargs="+", default=list(AMATEUR))
    im = sub.add_parser("import", help="the chosen games' PGNs and hints, outside the repository")
    im.add_argument("names", nargs="+")
    im.add_argument("--corpus", type=Path, default=CORPUS)
    im.add_argument("--pgns", type=Path, default=PGNS)
    sub.add_parser("hints", help="the corpus set's moments with the humans' comments near them")
    args = parser.parse_args(argv)
    if args.command == "lines":
        from .manifest import engine_path

        rows = lines(args.corpus, args.depth, engine_path(), args.out)
        print(json.dumps(summary(rows), indent=1))
    elif args.command == "select":
        cands = candidates(args.corpus, tuple(args.categories))
        for c in select(cands, args.games, args.per_study):
            print(json.dumps(c))
        print(f"{len(cands)} candidates", file=sys.stderr)
    elif args.command == "import":
        for entry in import_games(args.names, args.corpus, args.pgns):
            print(json.dumps(entry))
    else:
        from .manifest import MANIFEST

        entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["sets"].get("corpus") or []
        if not entries:
            raise SystemExit(
                "the corpus set is not built: python -m tools.rx manifest --sets corpus"
            )
        for row in moment_hints(entries):
            print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
