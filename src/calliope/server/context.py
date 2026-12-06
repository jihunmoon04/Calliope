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
import json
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
VERSION = 1  # a stored context of another version is built again
LIMIT = 7  # pieces at most for a tablebase probe (Syzygy's largest tables)
LICHESS = "https://tablebase.lichess.ovh/standard"
USER_AGENT = "Calliope (local chess commentary app)"
VALUE = {"win": 2, "cursed-win": 1, "draw": 0, "blessed-loss": -1, "loss": -2}  # the side to move's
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
        if hit is not None and hit[1] != last:
            out.append({"ply": ply, "eco": hit[0], "name": hit[1]})
            last = hit[1]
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
        self.source = "lichess"

    def _path(self, fen: str) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / (hashlib.sha256(fen.encode()).hexdigest()[:32] + ".json")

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
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body), encoding="utf-8")
        return _usable(body)


class SyzygyTablebase:
    """Syzygy files on this machine (python-chess); a position without its table has no verdict."""

    WDL = {2: "win", 1: "cursed-win", 0: "draw", -1: "blessed-loss", -2: "loss"}

    def __init__(self, path: Path) -> None:
        import chess.syzygy

        self.tables = chess.syzygy.open_tablebase(str(path))
        self.source = "syzygy"

    def _wdl(self, board: chess.Board) -> int | None:
        try:
            return self.tables.probe_wdl(board)
        except (KeyError, IndexError, chess.syzygy.MissingTableError):
            return None

    def probe(self, board: chess.Board) -> dict | None:
        own = self._wdl(board)
        if own is None:
            return None
        moves = []
        for move in board.legal_moves:
            san = board.san(move)
            board.push(move)
            wdl = 0 if board.is_insufficient_material() else self._wdl(board)
            if board.is_checkmate():
                wdl = -2
            elif board.is_stalemate():
                wdl = 0
            board.pop()
            if wdl is not None:
                moves.append({"uci": move.uci(), "san": san, "category": self.WDL[wdl]})
        moves.sort(key=lambda m: VALUE[m["category"]])  # the best for the mover first
        return {"category": self.WDL[own], "moves": moves}


def _usable(body: object) -> dict | None:
    if not isinstance(body, dict) or body.get("category") not in VALUE:
        return None  # "unknown", "maybe-win", "maybe-loss": no settled verdict
    moves = [m for m in body.get("moves") or [] if isinstance(m, dict) and m.get("category") in VALUE]
    return {"category": body["category"], "moves": moves}


def _absolute(board: chess.Board, category: str) -> int:
    value = VALUE[category]
    return value if board.turn == chess.WHITE else -value


def _numbered(board: chess.Board, san: str) -> str:
    return f"{board.fullmove_number}.{san}" if board.turn == chess.WHITE else f"{board.fullmove_number}...{san}"


def tablebase_marks(boards: list[chess.Board], probe: Callable[[chess.Board], dict | None],
                    limit: int = LIMIT) -> list[dict]:  # fmt: skip
    """The entry into the tablebase and each ply that made its mover's verdict worse."""

    verdicts: dict[int, dict | None] = {}

    def verdict(i: int) -> dict | None:
        if i not in verdicts:
            board = boards[i]
            small = chess.popcount(board.occupied) <= limit and not board.castling_rights
            if not small:
                verdicts[i] = None
            elif board.is_checkmate():  # the side to move has lost; no table is asked
                verdicts[i] = {"category": "loss", "moves": []}
            elif board.is_stalemate() or board.is_insufficient_material():
                verdicts[i] = {"category": "draw", "moves": []}
            else:
                verdicts[i] = probe(board)
        return verdicts[i]

    out, entered = [], False
    for ply in range(1, len(boards)):
        before, after = boards[ply - 1], boards[ply]
        now = verdict(ply)
        if now is None:
            continue
        result = _absolute(after, now["category"])
        if not entered:
            entered = True
            out.append({"ply": ply, "kind": "entry", "pieces": chess.popcount(after.occupied),
                        "result": RESULT[result]})  # fmt: skip
        then = verdict(ply - 1)
        if then is None:
            continue
        sign = 1 if before.turn == chess.WHITE else -1  # the mover's view
        was, now_value = sign * _absolute(before, then["category"]), sign * result
        if now_value < was:
            keep = [_numbered(before, m["san"]) for m in then["moves"]
                    if sign * _absolute(after, m["category"]) == was][:KEEP]  # fmt: skip
            out.append({"ply": ply, "kind": "drop", "before": RESULT[sign * was], "after": RESULT[result],
                        "keep": keep})  # fmt: skip
    return out


def game_context(start_fen: str, ucis: list[str], tablebase=None) -> dict:
    """`calliope_context_v1` of a game; `tablebase` is a prober (`probe`, `source`) or None."""

    boards = positions(start_fen, ucis)
    tb: dict = {"source": getattr(tablebase, "source", None), "limit": LIMIT, "marks": []}
    if tablebase is not None:
        try:
            tb["marks"] = tablebase_marks(boards, tablebase.probe)
        except (OSError, ValueError) as error:  # the network, a refused answer: told, not stored
            tb["error"] = str(error)[:200]
    return {"format": FORMAT, "version": VERSION, "openings": opening_marks(boards), "tablebase": tb}


def make_tablebase(spec: str | None, data: Path):
    """The prober `--tablebase` names: "off" or None -> None, "lichess" -> the API (answers kept
    under `data/tablebase`), a directory -> its Syzygy files."""

    if not spec or spec == "off":
        return None
    if spec == "lichess":
        return LichessTablebase(data / "tablebase")
    return SyzygyTablebase(Path(spec))
