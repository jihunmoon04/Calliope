"""RG-0, the reference-game experiment: can a similar position in real games show a club player a
playable plan? Not product code.

    python -m tools.refgames.experiment QUERIES.json PGN [PGN ...] --out OUT.json

QUERIES.json is a list of {"id", "fen", "played"} (a decision position and the move the player
chose there). For each query, every position of the PGN files (plies 12 to 140) with the same side
to move and the same material (each piece type of each colour counted) is scored by its distance:

    2 x the pawn squares that differ (a central file c-f counts 1.5)
  + the kings' Chebyshev distances, + 3 for a king on the other wing
  + 0.5 x the other pieces' squares that differ

The three nearest are kept, chosen before their outcome is read, and three random positions of the
same material as a control (a reservoir sample). Each keeps its game's headers, the ply, the next
eight moves and its distance's parts. `--engine` then reads, for each kept position, the reference
side's next move and its own moves over the next eight plies ("plan moves"), plays any of them
that is legal in the query position, and scores it against the engine's best there (a loss in
centipawns from the mover's view), beside the move the player chose.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.pgn

TYPES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
CENTRAL = chess.BB_FILE_C | chess.BB_FILE_D | chess.BB_FILE_E | chess.BB_FILE_F
FIRST, LAST = 12, 200  # plies of a reference game looked at (RG-0: 140)
KEEP = 3
CANDIDATES = 8  # RG-1: the nearest games kept before the engine's check
GATE = 50  # RG-1: a reference stands when one of its side's next four moves loses at most this
OWN = 4
AHEAD = 8  # plies of the reference game kept after the position


def signature(board: chess.Board) -> tuple:
    return (board.turn,) + tuple(chess.popcount(board.pieces_mask(t, c)) for c in chess.COLORS for t in TYPES)


def features(board: chess.Board) -> dict:
    return {"pawns": (int(board.pieces_mask(chess.PAWN, chess.WHITE)), int(board.pieces_mask(chess.PAWN, chess.BLACK))),
            "pieces": tuple(int(board.pieces_mask(t, c)) for c in chess.COLORS for t in TYPES[1:]),
            "kings": (board.king(chess.WHITE), board.king(chess.BLACK))}  # fmt: skip


def _wing(square: int) -> int:
    file = chess.square_file(square)
    return 0 if file <= 2 else 2 if file >= 5 else 1


def distance(q: dict, c: dict) -> tuple[float, dict]:
    pawn = 0.0
    for a, b in zip(q["pawns"], c["pawns"], strict=True):
        diff = a ^ b
        pawn += chess.popcount(diff & ~CENTRAL) + 1.5 * chess.popcount(diff & CENTRAL)
    king = 0.0
    for a, b in zip(q["kings"], c["kings"], strict=True):
        king += chess.square_distance(a, b) + (3 if _wing(a) != _wing(b) and 1 not in (_wing(a), _wing(b)) else 0)
    piece = sum(chess.popcount(a ^ b) for a, b in zip(q["pieces"], c["pieces"], strict=True))
    return 2 * pawn + king + 0.5 * piece, {"pawn": pawn, "king": king, "piece": piece}


def _headers(game: chess.pgn.Game) -> dict:
    h = game.headers
    return {k: h.get(k, "") for k in ("Event", "Date", "White", "Black", "WhiteElo", "BlackElo", "WhiteTitle",
                                      "BlackTitle", "Result", "TimeControl", "GameURL", "Opening")}  # fmt: skip


def scan(path: str, queries: list[dict], seed: int) -> dict:
    """One PGN file: per query, the nearest positions and a reservoir of random ones."""

    rng = random.Random(seed)
    qs = [(q["id"], signature(chess.Board(q["fen"])), features(chess.Board(q["fen"]))) for q in queries]
    by_sig: dict[tuple, list] = {}
    for qid, sig, feat in qs:
        by_sig.setdefault(sig, []).append((qid, feat))
    near = {q["id"]: [] for q in queries}  # (distance, parts, record), one position a game (RG-1)
    exclude = {tuple(x) for q in queries for x in q.get("exclude", [])}  # held-out games
    seen = {q["id"]: 0 for q in queries}
    pool = {q["id"]: [] for q in queries}
    games = positions = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        while True:
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            if game.headers.get("Result") not in ("1-0", "0-1", "1/2-1/2") or game.headers.get("Variant", "Standard") != "Standard":
                continue
            if "FEN" in game.headers:
                continue
            h = game.headers
            if (h.get("White"), h.get("Black"), h.get("Date")) in exclude:
                continue
            games += 1
            moves = list(game.mainline_moves())
            board = game.board()
            nearest: dict = {}  # RG-1: this game's nearest position to each query
            for ply, move in enumerate(moves[:LAST]):
                if ply >= FIRST:
                    hits = by_sig.get(signature(board))
                    if hits:
                        positions += 1
                        feat = features(board)
                        for qid, qfeat in hits:
                            d, parts = distance(qfeat, feat)
                            ref = None
                            if qid not in nearest or d < nearest[qid][0]:
                                nearest[qid] = (d, parts, ply, board.copy(stack=False))
                            seen[qid] += 1
                            if len(pool[qid]) < KEEP:
                                pool[qid].append((d, parts, ref or _record(game, board, moves, ply)))
                            else:
                                j = rng.randrange(seen[qid])
                                if j < KEEP:
                                    pool[qid][j] = (d, parts, ref or _record(game, board, moves, ply))
                board.push(move)
            for qid, (d, parts, ply, at) in nearest.items():
                best = near[qid]
                if len(best) < CANDIDATES or d < best[-1][0]:
                    best.append((d, parts, _record(game, at, moves, ply)))
                    best.sort(key=lambda x: x[0])
                    del best[CANDIDATES:]
    return {"games": games, "positions": positions, "near": near, "pool": pool, "seen": seen}


def _record(game: chess.pgn.Game, board: chess.Board, moves: list[chess.Move], ply: int) -> dict:
    ahead, b = [], board.copy(stack=False)
    for m in moves[ply : ply + AHEAD]:
        ahead.append(b.san(m))
        b.push(m)
    return {"headers": _headers(game), "ply": ply, "fen": board.fen(), "ahead": ahead,
            "ahead_uci": [m.uci() for m in moves[ply : ply + AHEAD]]}  # fmt: skip


def merge(parts: list[dict], queries: list[dict], seed: int) -> dict:
    rng = random.Random(seed)
    out = {}
    for q in queries:
        qid = q["id"]
        near = sorted((x for p in parts for x in p["near"][qid]), key=lambda x: x[0])[:CANDIDATES]
        weights = [(p["seen"][qid], p["pool"][qid]) for p in parts]
        pool = [x for _, xs in weights for x in xs]
        rng.shuffle(pool)
        out[qid] = {"seen": sum(p["seen"][qid] for p in parts),
                    "near": [{"distance": d, "parts": pt, **r} for d, pt, r in near],
                    "random": [{"distance": d, "parts": pt, **r} for d, pt, r in pool[:KEEP]]}  # fmt: skip
    return out


VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _material(board: chess.Board) -> int:
    """The side to move's material lead in pawns."""

    lead = sum(v * (len(board.pieces(t, board.turn)) - len(board.pieces(t, not board.turn))) for t, v in VALUE.items())
    return lead


def engine_scores(queries: list[dict], found: dict, engine_path: str, depth: int) -> None:
    """Each kept reference's moves played in the query position, scored by the engine."""

    import chess.engine

    with chess.engine.SimpleEngine.popen_uci(engine_path) as engine:
        def score(board: chess.Board, move: chess.Move | None = None) -> int:
            info = engine.analyse(board, chess.engine.Limit(depth=depth), root_moves=[move] if move else None)
            return info["score"].pov(board.turn).score(mate_score=10_000)

        for q in queries:
            board = chess.Board(q["fen"])
            best = score(board)
            played = chess.Move.from_uci(q["played"])
            q["engine"] = {"best": best, "played_loss": best - score(board, played)}
            q["open"] = abs(best) <= 200 and abs(_material(board)) <= 1  # RG-1: the game still open
            for kind in ("near", "random"):
                for ref in found[q["id"]][kind]:
                    side = chess.Board(ref["fen"]).turn
                    own = [u for i, u in enumerate(ref["ahead_uci"]) if i % 2 == 0]  # the reference side's moves
                    tried = []
                    for i, uci in enumerate(own):
                        move = chess.Move.from_uci(uci)
                        if move in board.legal_moves and board.turn == side:
                            tried.append({"move": board.san(move), "at": i, "loss": best - score(board, move)})
                    cited = next((t for t in tried if t["at"] < OWN and t["loss"] <= GATE), None)
                    ref["transfer"] = {"next": next((t for t in tried if t["at"] == 0), None), "cited": cited,
                                       "plan": tried, "legal": len(tried), "of": len(own)}  # fmt: skip
            # RG-1: the references that stand, the nearest first, three at most
            found[q["id"]]["accepted"] = [r for r in found[q["id"]]["near"] if r["transfer"]["cited"]][:KEEP]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("queries", type=Path)
    parser.add_argument("pgns", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--engine", default=None)
    parser.add_argument("--depth", type=int, default=14)
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--rescore", action="store_true", help="read the kept scan from --out, score again")
    args = parser.parse_args(argv)
    queries = json.loads(args.queries.read_text(encoding="utf-8"))
    if args.out.exists() and args.rescore:  # the scan kept: only the engine again
        found = json.loads(args.out.read_text(encoding="utf-8"))["found"]
    else:
        with ProcessPoolExecutor(max_workers=min(14, len(args.pgns))) as pool:
            parts = list(pool.map(scan, args.pgns, [queries] * len(args.pgns),
                                  [args.seed + i for i in range(len(args.pgns))]))  # fmt: skip
        found = merge(parts, queries, args.seed)
        print(f"games {sum(p['games'] for p in parts)}, matching positions {sum(p['positions'] for p in parts)}",
              file=sys.stderr)  # fmt: skip
        args.out.write_text(json.dumps({"queries": queries, "found": found}, ensure_ascii=False, indent=1),
                            encoding="utf-8")  # fmt: skip
    if args.engine:
        engine_scores(queries, found, args.engine, args.depth)
    args.out.write_text(json.dumps({"queries": queries, "found": found}, ensure_ascii=False, indent=1),
                        encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
