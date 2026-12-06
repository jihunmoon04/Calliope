"""PX-D P0 (§3.1, §3.2): a local index of the reference archive, and the query on it.

    python -m tools.positional.index build PGN [PGN ...] --out INDEX.sqlite [--floor 1800] [--workers 14]
    python -m tools.positional.index query INDEX.sqlite FEN [--floor 2000]

The index holds, for every game with a result, no custom start and both players rated at least the
build floor, its positions at plies 12–200, every second move of each side (plies 12, 13, 16, 17…;
one position a game survives the sampling): the side to move and material (`sig`), the pawn
bitboards, the king squares, the other pieces' squares (a byte each, in `sig`'s order) and the lower
of the two ratings. The game's headers and moves are stored once. A query may ask a higher floor than the build's.

A query finds the nearest position of each game to the given one, by RG-1's distance:
1. a material of at most `SCAN_LIMIT` positions is read whole (log key `scan`);
2. a larger one (a few full-board materials of the opening) through its pawns: the same pawns
   (`same_pawns`, an indexed lookup), then, when that gives too few games, one colour's pawns the
   same (`same_white_pawns`, `same_black_pawns`);
3. lenient material (owner, 2026-12-06), when the exact material gave fewer than `MIN_EXACT` games:
   one pawn more or fewer for either colour (+4), or a bishop for a knight or back (+3), each
   searched as in 1 and 2 with the unchanged colour's pawns.
Games that share the query's line move for move up to the matched ply keep only the higher rated
(§3.3, filter 2).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.pgn

TYPES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
CENTRAL = chess.BB_FILE_C | chess.BB_FILE_D | chess.BB_FILE_E | chess.BB_FILE_F
FIRST, LAST = 12, 200
BUILD_FLOOR = 1800  # P0 measures coverage at 1800, 2000 and 2200 on one index (Q1)
FLOOR = 2000  # Q1: both players 2000+
CANDIDATES = 12
MIN_EXACT = 5
SCAN_LIMIT = 300_000
PAWN_STEP, MINOR_SWAP = 4.0, 3.0
GAME_STRIDE = 10_000_000  # game ids: shard * stride + the shard's own number
FORMAT = "px_index_v1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (id INTEGER PRIMARY KEY, elo INTEGER, headers TEXT, moves TEXT);
CREATE TABLE IF NOT EXISTS positions (sig INTEGER, game INTEGER, ply INTEGER, elo INTEGER,
                                      wp INTEGER, bp INTEGER, kings INTEGER, pieces BLOB);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""
HEADERS = ("Event", "Site", "Date", "Round", "White", "Black", "WhiteElo", "BlackElo", "WhiteTitle", "BlackTitle",
           "Result", "TimeControl", "GameURL", "Opening", "ECO")  # fmt: skip


def _s64(x: int) -> int:
    return x - (1 << 64) if x >= 1 << 63 else x


def _u64(x: int) -> int:
    return x & ((1 << 64) - 1)


def counts(board: chess.Board) -> tuple[int, ...]:
    return tuple(chess.popcount(board.pieces_mask(t, c)) for c in chess.COLORS for t in TYPES)


def sig_key(turn: bool, cs: tuple[int, ...]) -> int:
    """The side to move and the count of each piece type per colour (black first, as `chess.COLORS`), packed."""

    key = int(turn)
    for n in cs:
        key = key * 16 + min(n, 15)
    return key


def features(board: chess.Board) -> dict:
    return {"pawns": (int(board.pieces_mask(chess.PAWN, chess.WHITE)), int(board.pieces_mask(chess.PAWN, chess.BLACK))),
            "pieces": tuple(int(board.pieces_mask(t, c)) for c in chess.COLORS for t in TYPES[1:]),
            "kings": (board.king(chess.WHITE), board.king(chess.BLACK))}  # fmt: skip


def _wing(square: int) -> int:
    file = chess.square_file(square)
    return 0 if file <= 2 else 2 if file >= 5 else 1


def distance(q: dict, c: dict) -> float:
    """RG-1's distance: 2 x differing pawn squares (central files 1.5), the kings' Chebyshev
    distances (+3 for a king on the other wing), 0.5 x the other pieces' differing squares."""

    pawn = 0.0
    for a, b in zip(q["pawns"], c["pawns"], strict=True):
        diff = a ^ b
        pawn += chess.popcount(diff & ~CENTRAL) + 1.5 * chess.popcount(diff & CENTRAL)
    king = 0.0
    for a, b in zip(q["kings"], c["kings"], strict=True):
        king += chess.square_distance(a, b) + (
            3 if _wing(a) != _wing(b) and 1 not in (_wing(a), _wing(b)) else 0
        )
    piece = sum(chess.popcount(a ^ b) for a, b in zip(q["pieces"], c["pieces"], strict=True))
    return 2 * pawn + king + 0.5 * piece


def kept(ply: int) -> bool:
    """Every second move of each side: plies 12, 13, 16, 17, 20, 21…"""

    return (ply // 2) % 2 == 0


def pack_pieces(boards: tuple[int, ...]) -> bytes:
    """The other pieces' squares, a byte each, by colour and type in `features`' order."""

    return bytes(sq for bb in boards for sq in chess.scan_forward(bb))


def unpack_pieces(blob: bytes, cs: tuple[int, ...]) -> tuple[int, ...]:
    """`pack_pieces` back to bitboards, with the counts of `counts` (white P N B R Q, black P N B R Q)."""

    out, i = [], 0
    for n in (cs[1], cs[2], cs[3], cs[4], cs[6], cs[7], cs[8], cs[9]):
        bb = 0
        for sq in blob[i : i + n]:
            bb |= 1 << sq
        out.append(bb)
        i += n
    return tuple(out)


def _elo(headers) -> int:
    try:
        return min(int(headers.get("WhiteElo", "")), int(headers.get("BlackElo", "")))
    except ValueError:
        return 0


def _usable(headers, floor: int) -> bool:
    return (headers.get("Result") in ("1-0", "0-1", "1/2-1/2") and headers.get("Variant", "Standard") == "Standard"
            and "FEN" not in headers and _elo(headers) >= floor)  # fmt: skip


def build_shard(pgn: str, out: str, shard: int, floor: int = BUILD_FLOOR) -> dict:
    """One PGN file into its own SQLite file; game ids start at `shard * GAME_STRIDE`."""

    started = time.perf_counter()
    con = sqlite3.connect(out)
    con.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
    games = positions = seen = 0
    rows: list[tuple] = []
    with open(pgn, encoding="utf-8", errors="replace") as handle:
        while True:
            offset = handle.tell()
            headers = chess.pgn.read_headers(handle)
            if headers is None:
                break
            seen += 1
            if not _usable(headers, floor):
                continue
            handle.seek(offset)
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            moves = list(game.mainline_moves())
            if game.errors or len(moves) <= FIRST:  # an illegal move cuts the record short
                continue
            gid = shard * GAME_STRIDE + games
            games += 1
            elo = _elo(headers)
            h = {k: headers[k] for k in HEADERS if k in headers}
            con.execute("INSERT INTO games VALUES (?,?,?,?)",
                        (gid, elo, json.dumps(h, ensure_ascii=False), " ".join(m.uci() for m in moves)))  # fmt: skip
            board = game.board()
            for ply, move in enumerate(moves[:LAST]):
                if ply >= FIRST and kept(ply):
                    f = features(board)
                    rows.append((sig_key(board.turn, counts(board)), gid, ply, elo, _s64(f["pawns"][0]),
                                 _s64(f["pawns"][1]), f["kings"][0] * 64 + f["kings"][1],
                                 pack_pieces(f["pieces"])))  # fmt: skip
                    positions += 1
                board.push(move)
            if len(rows) > 200_000:
                con.executemany("INSERT INTO positions VALUES (?,?,?,?,?,?,?,?)", rows)
                rows.clear()
    con.executemany("INSERT INTO positions VALUES (?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    return {"pgn": pgn, "seen": seen, "games": games, "positions": positions,
            "seconds": round(time.perf_counter() - started, 1)}  # fmt: skip


def build(pgns: list[str], out: Path, floor: int = BUILD_FLOOR, workers: int = 14) -> dict:
    started = time.perf_counter()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / (out.name + ".shards")
    work.mkdir(exist_ok=True)
    shards = [str(work / f"{i:03d}.sqlite") for i in range(len(pgns))]
    for s in shards:
        Path(s).unlink(missing_ok=True)
    with ProcessPoolExecutor(max_workers=min(workers, len(pgns))) as pool:
        parts = list(pool.map(build_shard, pgns, shards, range(len(pgns)), [floor] * len(pgns)))
    out.unlink(missing_ok=True)
    con = sqlite3.connect(out)
    con.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
    for s in shards:
        con.execute("ATTACH DATABASE ? AS shard", (s,))
        con.execute("INSERT INTO games SELECT * FROM shard.games")
        con.execute("INSERT INTO positions SELECT * FROM shard.positions")
        con.commit()
        con.execute("DETACH DATABASE shard")
    merged = time.perf_counter()
    con.executescript("""
        CREATE INDEX pos_pawns ON positions (sig, wp, bp);
        CREATE INDEX pos_black ON positions (sig, bp);
        CREATE TABLE sigs AS SELECT sig, COUNT(*) AS n FROM positions GROUP BY sig;
        CREATE UNIQUE INDEX sigs_key ON sigs (sig);
    """)
    summary = {"format": FORMAT, "floor": floor, "first": FIRST, "last": LAST,
               "sources": [Path(p).name for p in pgns],
               "games": sum(p["games"] for p in parts), "games_seen": sum(p["seen"] for p in parts),
               "positions": sum(p["positions"] for p in parts),
               "build_seconds": round(merged - started, 1),
               "index_seconds": round(time.perf_counter() - merged, 1)}  # fmt: skip
    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?,?)", [(k, json.dumps(v)) for k, v in summary.items()]
    )
    con.commit()
    con.execute("VACUUM")
    con.close()
    for s in shards:
        Path(s).unlink(missing_ok=True)
    work.rmdir()
    summary["bytes"] = out.stat().st_size
    return summary


def _row_features(row, cs: tuple[int, ...]) -> dict:
    wp, bp, kings, pieces = row
    return {
        "pawns": (_u64(wp), _u64(bp)),
        "kings": (kings // 64, kings % 64),
        "pieces": unpack_pieces(pieces, cs),
    }


def _lenient(cs: tuple[int, ...]) -> list[tuple[tuple[int, ...], float, str]]:
    """Material near the query's: one pawn more or fewer for a colour, or a bishop for a knight or
    back. `cs` is ordered white P N B R Q, black P N B R Q (`chess.COLORS`); the colour whose pawns
    changed is named."""

    out = []
    for colour, base in (("white", 0), ("black", 5)):
        for step in (1, -1):
            c = list(cs)
            c[base] += step
            if 0 <= c[base] <= 8:
                out.append((tuple(c), PAWN_STEP, colour))
        for a, b in ((1, 2), (2, 1)):  # knight -> bishop, bishop -> knight
            c = list(cs)
            if c[base + a] > 0:
                c[base + a] -= 1
                c[base + b] += 1
                out.append((tuple(c), MINOR_SWAP, "both"))
    return out


class Index:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.con = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.meta = {k: json.loads(v) for k, v in self.con.execute("SELECT key, value FROM meta")}

    def identity(self) -> str:
        m = self.meta
        return f"{m['format']}:{m['floor']}:{len(m['sources'])}:{m['games']}:{m['positions']}"

    def size(self, sig: int) -> int:
        row = self.con.execute("SELECT n FROM sigs WHERE sig = ?", (sig,)).fetchone()
        return row[0] if row else 0

    def _rows(self, sql: str, args: tuple):
        return self.con.execute(
            f"SELECT game, ply, wp, bp, kings, pieces FROM positions WHERE {sql}", args
        )

    def _collect(
        self, best: dict, rows, qf: dict, penalty: float, cs: tuple[int, ...], stage: str
    ) -> int:
        n = 0
        for game, ply, wp, bp, kings, pieces in rows:
            n += 1
            d = distance(qf, _row_features((wp, bp, kings, pieces), cs)) + penalty
            if game not in best or d < best[game][0]:
                best[game] = (d, ply, stage)
        return n

    def _search(self, best: dict, turn: bool, cs: tuple[int, ...], qf: dict, penalty: float, floor: int, *,
                pawns: str, tag: str) -> dict:  # fmt: skip
        """Stages 1–3 for one material; `pawns` names which pawns must equal the query's ("both",
        "white" or "black" for lenient pawn steps, where the other colour's count changed). A material
        of at most `SCAN_LIMIT` positions is read whole; a larger one (a few full-board materials of
        the opening) only through its pawns, the same first and one colour's the same when that gives
        too few games."""

        sig = sig_key(turn, cs)
        wp, bp = _s64(qf["pawns"][0]), _s64(qf["pawns"][1])
        seen = {}
        if self.size(sig) <= SCAN_LIMIT:
            seen["scan"] = self._collect(
                best, self._rows("sig = ? AND elo >= ?", (sig, floor)), qf, penalty, cs, tag
            )
            return seen
        if pawns == "both":
            seen["same_pawns"] = self._collect(best, self._rows("sig = ? AND wp = ? AND bp = ? AND elo >= ?",
                                                                 (sig, wp, bp, floor)), qf, penalty, cs, tag)  # fmt: skip
        if len(best) < CANDIDATES:
            if pawns in ("both", "white"):
                seen["same_white_pawns"] = self._collect(best, self._rows("sig = ? AND wp = ? AND bp != ? AND elo >= ?",
                                                                           (sig, wp, bp, floor)), qf, penalty, cs, tag)  # fmt: skip
            if pawns in ("both", "black"):
                seen["same_black_pawns"] = self._collect(best, self._rows("sig = ? AND bp = ? AND wp != ? AND elo >= ?",
                                                                           (sig, bp, wp, floor)), qf, penalty, cs, tag)  # fmt: skip
        return seen

    def query(self, fen: str, *, floor: int = FLOOR, k: int = CANDIDATES, exclude=frozenset(),
              lenient: bool = True) -> dict:  # fmt: skip
        """The `k` nearest games to the position, one position a game, nearest first."""

        started = time.perf_counter()
        board = chess.Board(fen)
        cs = counts(board)
        qf = features(board)
        best: dict[int, tuple[float, int, str]] = {}
        stages = {
            "exact": self._search(best, board.turn, cs, qf, 0.0, floor, pawns="both", tag="exact")
        }
        exact_games = len(best)
        if lenient and exact_games < MIN_EXACT:
            for c, penalty, changed in _lenient(cs):
                pawns = {"black": "white", "white": "black", "both": "both"}[
                    changed
                ]  # the unchanged pawns
                stages[f"lenient:{changed}:{penalty}"] = self._search(best, board.turn, c, qf, penalty, floor,
                                                                      pawns=pawns, tag="lenient")  # fmt: skip
        ranked = sorted(best.items(), key=lambda x: (x[1][0], x[0]))
        out, lines = [], {}
        for game, (d, ply, stage) in ranked:
            if len(out) >= k:
                break
            elo, headers, moves = self.con.execute(
                "SELECT elo, headers, moves FROM games WHERE id = ?", (game,)
            ).fetchone()
            h = json.loads(headers)
            if (h.get("White"), h.get("Black"), h.get("Date")) in exclude:
                continue
            moves = moves.split()
            line = " ".join(moves[:ply])
            if line in lines:  # §3.3 filter 2: a shared line, the higher rated kept
                other = lines[line]
                if other["elo"] >= elo:
                    continue
                out.remove(other)
            ref = {"game": game, "ply": ply, "distance": round(d, 1), "stage": stage, "elo": elo, "headers": h,
                   "moves": moves}  # fmt: skip
            lines[line] = ref
            out.append(ref)
        return {"references": out, "exact_games": exact_games, "games": len(best), "stages": stages,
                "seconds": round(time.perf_counter() - started, 3)}  # fmt: skip


def reference_board(ref: dict) -> chess.Board:
    board = chess.Board()
    for uci in ref["moves"][: ref["ply"]]:
        board.push_uci(uci)
    return board


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("pgns", nargs="+")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--floor", type=int, default=BUILD_FLOOR)
    b.add_argument("--workers", type=int, default=14)
    q = sub.add_parser("query")
    q.add_argument("index", type=Path)
    q.add_argument("fen")
    q.add_argument("--floor", type=int, default=FLOOR)
    args = parser.parse_args(argv)
    if args.command == "build":
        print(json.dumps(build(args.pgns, args.out, args.floor, args.workers), indent=1))
        return 0
    found = Index(args.index).query(args.fen, floor=args.floor)
    for ref in found["references"]:
        ref["fen"] = reference_board(ref).fen()
        del ref["moves"]
    print(json.dumps(found, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
