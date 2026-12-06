"""A game's context from prior data (CX-1): opening names and endgame tablebase verdicts.

The data is its own evidence: an opening name is the lichess-org/chess-openings table's (CC0 1.0,
`data/openings.tsv`, built by `tools/serve/build_openings.py`), a tablebase verdict is Syzygy's,
read from local files or from the Lichess tablebase API. Nothing here is a claim of the reasoner.

`game_context(start_fen, ucis, tablebase)` returns `calliope_context_v1`:

    {"format": "calliope_context_v1",
     "openings": [{"ply", "eco", "name"}],    # each ply that reaches a new named position
     "tablebase": {"source", "limit", "marks": [...], "error"?}}

A tablebase mark is the first ply whose position has at most `limit` pieces and a verdict
(`entry`, with `result`), or a ply after which its mover's verdict is worse than before it
(`drop`, with `before`, `after` and up to three moves that kept `before`, `keep`). Results are
absolute: `white_win`, `white_cursed` (a win the fifty-move rule draws), `draw`, `black_cursed`,
`black_win`.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from functools import cache
from importlib import resources
from pathlib import Path

import chess

FORMAT = "calliope_context_v1"
VERSION = 2  # a stored context of another version is built again (2: after the review)
LIMIT = 7  # pieces at most for a tablebase probe (Syzygy's largest tables)
LICHESS = "https://tablebase.lichess.ovh/standard"
USER_AGENT = "Calliope (local chess commentary app)"
VALUE = {"win": 2, "cursed-win": 1, "draw": 0, "blessed-loss": -1, "loss": -2}  # the side to move's
# what a verdict is worth under the fifty-move rule: a cursed win and a blessed loss are draws, so
# only a real win or loss changing is a drop
EFFECTIVE = {"win": 2, "cursed-win": 0, "draw": 0, "blessed-loss": 0, "loss": -2}
RESULT = {2: "white_win", 1: "white_cursed", 0: "draw", -1: "black_cursed", -2: "black_win"}
KEEP = 3


@cache
def openings() -> dict[str, tuple[str, str]]:
    """The opening table: EPD -> (eco, name)."""

    text = resources.files("calliope.server").joinpath("data/openings.tsv").read_text(encoding="utf-8")
    out = {}
    for line in text.splitlines():
        if line and not line.startswith("#"):
            eco, name, epd = line.split("\t")
            out[epd] = (eco, name)
    return out


def positions(start_fen: str, ucis: list[str]) -> list[chess.Board]:
    """The board before the first move and after each move."""

    board = chess.Board(start_fen)
    out = [board.copy()]
    for uci in ucis:
        board.push_uci(uci)
        out.append(board.copy())
    return out


def opening_marks(boards: list[chess.Board]) -> list[dict]:
    """Each ply whose position is named, when the name is new."""

    table, out, last = openings(), [], None
    for ply, board in enumerate(boards[1:], 1):
        hit = table.get(board.epd())
        if hit is not None and hit != last:  # one name can cover two codes (1.Nf3 A04, 1...Nf6 A05)
            out.append({"ply": ply, "eco": hit[0], "name": hit[1]})
            last = hit
    return out


# -- tablebase probes ------------------------------------------------------------------------------
# A probe of a position returns {"category", "moves": [{"uci", "san", "category"}]} or None (no
# verdict). A move's category is the side to move's after it, as the Lichess API states it.


class LichessTablebase:
    """The Lichess tablebase API, one request at a time, each answer kept in `cache_dir`."""

    def __init__(self, cache_dir: Path | None, opener: Callable = urllib.request.urlopen,
                 sleep: Callable[[float], None] = time.sleep) -> None:  # fmt: skip
        self.cache_dir = cache_dir
        self.opener = opener
        self.sleep = sleep
        self.lock = threading.Lock()  # the API asks for one request at a time
        self.source = self.identity = "lichess"

    def _path(self, fen: str) -> Path | None:
        if self.cache_dir is None:
            return None
        parts = fen.split()
        key = " ".join(parts[:5] + ["1"])  # the move number changes no verdict; the halfmove clock does
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")

    def probe(self, board: chess.Board) -> dict | None:
        fen = board.fen()
        path = self._path(fen)
        if path is not None and path.exists():
            try:
                return _usable(json.loads(path.read_text(encoding="utf-8")))
            except ValueError:
                pass
        url = LICHESS + "?" + urllib.parse.urlencode({"fen": fen})
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with self.lock:
            for attempt in range(3):
                try:
                    with self.opener(request, timeout=15) as response:
                        body = json.loads(response.read().decode("utf-8"))
                    break
                except urllib.error.HTTPError as error:
                    if error.code == 429 and attempt < 2:  # the API's rule: wait a minute
                        self.sleep(60)
                        continue
                    raise
        if path is not None and isinstance(body, dict) and isinstance(body.get("category"), str):
            path.parent.mkdir(parents=True, exist_ok=True)  # only an answer of the API's shape is kept
            temporary = path.with_suffix(f".{threading.get_ident()}.tmp")
            temporary.write_text(json.dumps(body), encoding="utf-8")
            os.replace(temporary, path)  # whole or absent
        return _usable(body)


def _settled(board: chess.Board) -> str | None:
    """The side to move's result read from the board alone: mate, stalemate, bare material, the
    75-move rule, a fifth repetition (automatic draws, FIDE 9.6); else None."""

    if board.is_checkmate():
        return "loss"
    if (board.is_stalemate() or board.is_insufficient_material() or board.is_seventyfive_moves()
            or board.is_fivefold_repetition()):  # fmt: skip
        return "draw"
    return None


class SyzygyTablebase:
    """Syzygy files on this machine (python-chess); a position without its table has no verdict.
    WDL assumes a fresh fifty-move count, so a win or a loss is checked against the halfmove clock
    with DTZ: one that needs more plies before a capture or a pawn move than the clock leaves is a
    cursed win (a blessed loss). DTZ may be off by one ply (python-chess's rounding)."""

    WDL = {2: "win", 1: "cursed-win", 0: "draw", -1: "blessed-loss", -2: "loss"}

    def __init__(self, path: Path) -> None:
        import chess.syzygy

        self.tables = chess.syzygy.open_tablebase(str(path))
        self.source = "syzygy"
        names = sorted(p.name for p in Path(path).iterdir() if p.suffix in (".rtbw", ".rtbz"))
        digest = hashlib.sha256("\n".join(names).encode()).hexdigest()[:12]
        self.identity = f"syzygy:{len(names)}:{digest}"  # other tables: the kept contexts are rebuilt

    def category(self, board: chess.Board) -> str | None:
        import chess.syzygy

        settled = _settled(board)
        if settled is not None:
            return settled
        try:
            wdl = self.tables.probe_wdl(board)
        except (KeyError, IndexError, chess.syzygy.MissingTableError):
            return None
        if wdl in (2, -2):
            try:
                dtz = self.tables.probe_dtz(board)
            except (KeyError, IndexError, chess.syzygy.MissingTableError):
                return self.WDL[wdl]
            if board.halfmove_clock + abs(dtz) > 100:  # the fifty-move rule comes first
                return "cursed-win" if wdl == 2 else "blessed-loss"
        return self.WDL[wdl]

    def probe(self, board: chess.Board) -> dict | None:
        own = self.category(board)
        if own is None:
            return None
        moves = []
        for move in board.legal_moves:
            san = board.san(move)
            board.push(move)
            category = self.category(board)
            board.pop()
            if category is not None:
                moves.append({"uci": move.uci(), "san": san, "category": category})
        moves.sort(key=lambda m: VALUE[m["category"]])  # the best for the mover first
        return {"category": own, "moves": moves}


def _usable(body: object) -> dict | None:
    if not isinstance(body, dict) or body.get("category") not in VALUE:
        return None  # "unknown", "maybe-win", "maybe-loss": no settled verdict
    moves = [m for m in body.get("moves") or [] if isinstance(m, dict) and m.get("category") in VALUE]
    return {"category": body["category"], "moves": moves}


def _absolute(board: chess.Board, category: str) -> int:
    value = VALUE[category]
    return value if board.turn == chess.WHITE else -value


def _effective(board: chess.Board, category: str) -> int:
    value = EFFECTIVE[category]
    return value if board.turn == chess.WHITE else -value


def _numbered(board: chess.Board, san: str) -> str:
    return f"{board.fullmove_number}.{san}" if board.turn == chess.WHITE else f"{board.fullmove_number}...{san}"


PROBE_ERRORS = (OSError, ValueError, http.client.HTTPException)  # the network, a refused answer


def tablebase_marks(boards: list[chess.Board], probe: Callable[[chess.Board], dict | None],
                    limit: int = LIMIT) -> tuple[list[dict], str | None]:  # fmt: skip
    """The entry into the tablebase and each ply that made its mover's verdict worse under the
    fifty-move rule; and the error that stopped the probes (the marks before it are kept)."""

    verdicts: dict[int, dict | None] = {}

    def verdict(i: int) -> dict | None:
        if i not in verdicts:
            board = boards[i]
            small = chess.popcount(board.occupied) <= limit and not board.castling_rights
            settled = _settled(board) if small else None
            if not small:
                verdicts[i] = None
            elif settled is not None:  # read from the board; no table is asked
                verdicts[i] = {"category": settled, "moves": []}
            else:
                verdicts[i] = probe(board)
        return verdicts[i]

    out, entered = [], False
    for ply in range(1, len(boards)):
        before, after = boards[ply - 1], boards[ply]
        try:
            now = verdict(ply)
            then = verdict(ply - 1) if now is not None else None
        except PROBE_ERRORS as error:
            return out, str(error)[:200] or type(error).__name__
        if now is None:
            continue
        result = _absolute(after, now["category"])
        if not entered:
            entered = True
            out.append({"ply": ply, "kind": "entry", "pieces": chess.popcount(after.occupied),
                        "result": RESULT[result]})  # fmt: skip
        if then is None:
            continue
        sign = 1 if before.turn == chess.WHITE else -1  # the mover's view
        target = sign * _effective(before, then["category"])
        if sign * _effective(after, now["category"]) < target:
            keep = [_numbered(before, m["san"]) for m in then["moves"]
                    if sign * _effective(after, m["category"]) == target][:KEEP]  # fmt: skip
            out.append({"ply": ply, "kind": "drop", "before": RESULT[_absolute(before, then["category"])],
                        "after": RESULT[result], "keep": keep})  # fmt: skip
    return out, None


def game_context(start_fen: str, ucis: list[str], tablebase=None) -> dict:
    """`calliope_context_v1` of a game; `tablebase` is a prober (`probe`, `source`) or None."""

    boards = positions(start_fen, ucis)
    tb: dict = {"source": getattr(tablebase, "source", None), "identity": getattr(tablebase, "identity", None),
                "limit": LIMIT, "marks": []}  # fmt: skip
    if tablebase is not None:
        tb["marks"], error = tablebase_marks(boards, tablebase.probe)
        if error is not None:  # the marks before it stand; the context is not kept, so it resumes
            tb["error"] = error
    return {"format": FORMAT, "version": VERSION, "openings": opening_marks(boards), "tablebase": tb}


def make_tablebase(spec: str | None, data: Path):
    """The prober `--tablebase` names: "off" or None -> None, "lichess" -> the API (answers kept
    under `data/tablebase`), a directory -> its Syzygy files."""

    if not spec or spec == "off":
        return None
    if spec == "lichess":
        return LichessTablebase(data / "tablebase")
    return SyzygyTablebase(Path(spec))
