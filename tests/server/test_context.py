"""CX-1: a game's context from prior data: opening names and tablebase verdicts."""

from __future__ import annotations

import http.client
import io
import json
import threading
import urllib.error

import chess
from helpers import RATED, slot
from test_jobs import accept, stub
from test_web import VIEWER, call, post

from calliope.server.context import (
    LichessTablebase,
    SyzygyTablebase,
    game_context,
    make_tablebase,
    openings,
    opening_marks,
    positions,
    tablebase_marks,
)
from calliope.server.jobs import Jobs
from calliope.server.web import serve

SCANDINAVIAN = ["e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5a5"]
# the owner's game after 63...Qxh8+: 64.Kxh8 draws (bare kings), the played 64.Kf7 loses
QUEEN_TAKEN = "6Kq/8/8/8/8/5k2/8/8 w - - 0 64"


def _ucis(sans: str, fen: str = chess.STARTING_FEN) -> list[str]:
    board, out = chess.Board(fen), []
    for san in sans.split():
        move = board.parse_san(san)
        out.append(move.uci())
        board.push(move)
    return out


def test_the_opening_table_names_positions() -> None:
    table = openings()
    assert len(table) > 3000
    marks = opening_marks(positions(chess.STARTING_FEN, SCANDINAVIAN))
    assert [m["ply"] for m in marks] == [1, 2, 4, 6]  # each new name once
    assert marks[-1] == {"ply": 6, "eco": "B01", "name": "Scandinavian Defense: Main Line"}


def test_a_transposition_finds_its_name() -> None:
    """The table is keyed by position: another move order reaching it is named the same."""

    direct = opening_marks(positions(chess.STARTING_FEN, _ucis("d4 d5 c4 e6")))[-1]
    other = opening_marks(positions(chess.STARTING_FEN, _ucis("c4 e6 d4 d5")))[-1]
    assert direct["name"] == other["name"] and direct["ply"] == other["ply"] == 4


class Fake:
    """A prober from a table of FEN -> verdict; it counts its probes."""

    source = identity = "fake"

    def __init__(self, table: dict[str, dict]) -> None:
        self.table, self.asked = table, []

    def probe(self, board):
        self.asked.append(board.fen())
        return self.table.get(board.fen())


def test_a_move_that_throws_away_the_draw_is_marked() -> None:
    after = chess.Board(QUEEN_TAKEN)
    after.push_uci("g8f7")
    fake = Fake({
        QUEEN_TAKEN: {"category": "draw", "moves": [{"san": "Kxh8", "category": "draw"},
                                                    {"san": "Kf7", "category": "win"}]},
        after.fen(): {"category": "win", "moves": []},
    })  # fmt: skip
    marks, error = tablebase_marks(positions(QUEEN_TAKEN, ["g8f7"]), fake.probe)
    assert error is None
    assert marks == [
        {"ply": 1, "kind": "entry", "pieces": 3, "result": "black_win"},
        {"ply": 1, "kind": "drop", "before": "draw", "after": "black_win", "keep": ["64.Kxh8"]},
    ]


def test_the_entry_is_told_once_and_only_drops_after_it() -> None:
    """Bare kings after a capture: one entry, no drop, and a finished position needs no probe."""

    start = "8/8/8/8/5k2/8/6q1/7K w - - 0 1"  # White in check takes the queen
    ucis = _ucis("Kxg2", start)
    fake = Fake({start: {"category": "draw", "moves": [{"san": "Kxg2", "category": "draw"}]}})
    marks, _ = tablebase_marks(positions(start, ucis), fake.probe)
    assert marks == [{"ply": 1, "kind": "entry", "pieces": 2, "result": "draw"}]
    assert fake.asked == [start]  # the bare kings were drawn by material, not asked


def test_large_positions_and_unsettled_verdicts_are_skipped() -> None:
    fake = Fake({})
    assert tablebase_marks(positions(chess.STARTING_FEN, SCANDINAVIAN), fake.probe) == ([], None)
    assert fake.asked == []  # 32 pieces: never asked


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_lichess_prober_keeps_its_answers_and_waits_on_429(tmp_path) -> None:
    calls, slept = [], []
    answers = [urllib.error.HTTPError("u", 429, "slow down", {}, None),
               Response(json.dumps({"category": "draw", "moves": []}).encode())]  # fmt: skip

    def opener(request, timeout):
        calls.append(request.full_url)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    tb = LichessTablebase(tmp_path, opener=opener, sleep=slept.append)
    board = chess.Board(QUEEN_TAKEN)
    assert tb.probe(board) == {"category": "draw", "moves": []}
    assert slept == [60] and len(calls) == 2 and "fen=6Kq%2F8" in calls[0]
    assert tb.probe(board) == {"category": "draw", "moves": []}  # from the kept answer
    assert len(calls) == 2


def test_a_failing_tablebase_is_told_not_hidden() -> None:
    class Down:
        source = "lichess"

        def probe(self, board):
            raise OSError("no network")

    context = game_context(QUEEN_TAKEN, ["g8f7"], Down())
    assert context["tablebase"]["error"] == "no network" and context["tablebase"]["marks"] == []
    assert game_context(QUEEN_TAKEN, ["g8f7"], None)["tablebase"] == {
        "source": None, "identity": None, "limit": 7, "marks": []}


def test_make_tablebase(tmp_path) -> None:
    assert make_tablebase("off", tmp_path) is None and make_tablebase(None, tmp_path) is None
    tb = make_tablebase("lichess", tmp_path)
    assert isinstance(tb, LichessTablebase) and tb.cache_dir == tmp_path / "tablebase"


def test_the_context_route_builds_once_and_keeps_it(tmp_path) -> None:
    table = Jobs(tmp_path, slot()[0], analyse=stub, queue_limit=3, check=accept)
    table.recover()
    server = serve(table, VIEWER, port=0)
    fake = Fake({})
    server.tablebase = fake
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        assert call(port, "GET", f"/api/games/{'a' * 64}/context")[0] == 404
        _, _, body = post(port, {"pgn": RATED})
        jid = json.loads(body)["id"]
        code, _, body = call(port, "GET", f"/api/games/{jid}/context")
        context = json.loads(body)
        assert code == 200 and context["format"] == "calliope_context_v1"
        assert context["openings"][-1]["name"] == "Scandinavian Defense: Modern Variation"
        assert context["tablebase"]["source"] == "fake"
        assert (tmp_path / "games" / jid / "context.json").exists()
        server.tablebase = None  # another source: built again, not read back
        _, _, body = call(port, "GET", f"/api/games/{jid}/context")
        assert json.loads(body)["tablebase"]["source"] is None
    finally:
        server.shutdown()
        server.server_close()


def test_one_name_under_two_codes_is_told_at_each() -> None:
    """Review: 1.Nf3 (A04) and 1...Nf6 (A05) are both "Zukertort Opening"; the second is named too."""

    marks = opening_marks(positions(chess.STARTING_FEN, _ucis("Nf3 Nf6")))
    assert [(m["ply"], m["eco"]) for m in marks] == [(1, "A04"), (2, "A05")]


def test_a_drawn_category_changing_is_no_drop() -> None:
    """Under the fifty-move rule a cursed win is a draw: a win turning cursed is a drop, a cursed
    win turning into a plain draw is not."""

    start = "8/8/8/4k3/8/8/6Q1/7K w - - 0 1"
    ucis = _ucis("Qg3 Kd4", start)
    boards = positions(start, ucis)
    fens = [b.fen() for b in boards]
    fake = Fake({
        fens[0]: {"category": "win", "moves": [{"san": "Qg3", "category": "blessed-loss"},
                                               {"san": "Qg5+", "category": "loss"}]},
        fens[1]: {"category": "blessed-loss", "moves": []},
        fens[2]: {"category": "draw", "moves": []},  # a cursed win (White's) becoming a draw
    })  # fmt: skip
    marks, _ = tablebase_marks(boards, fake.probe)
    assert [m["kind"] for m in marks] == ["entry", "drop"]
    assert marks[1] == {"ply": 1, "kind": "drop", "before": "white_win", "after": "white_cursed",
                        "keep": ["1.Qg5+"]}  # fmt: skip


def test_an_error_keeps_the_marks_found_before_it() -> None:
    """Review: a failure late in the game keeps the verified marks and says why it stopped."""

    after = chess.Board(QUEEN_TAKEN)
    after.push_uci("g8f7")
    table = {QUEEN_TAKEN: {"category": "draw", "moves": [{"san": "Kxh8", "category": "draw"}]},
             after.fen(): {"category": "win", "moves": []}}  # fmt: skip

    class Flaky:
        source = identity = "lichess"

        def probe(self, board):
            if board.fen() in table:
                return table[board.fen()]
            raise http.client.IncompleteRead(b"{")

    context = game_context(QUEEN_TAKEN, ["g8f7", "f3e4"], Flaky())
    assert [m["kind"] for m in context["tablebase"]["marks"]] == ["entry", "drop"]
    assert "IncompleteRead" in context["tablebase"]["error"] or context["tablebase"]["error"]


class Tables:
    """Syzygy tables that answer WDL and DTZ from a table of FEN -> (wdl, dtz)."""

    def __init__(self, answers: dict[str, tuple[int, int]]) -> None:
        self.answers, self.asked = answers, []

    def probe_wdl(self, board):
        self.asked.append(board.fen())
        return self.answers[board.board_fen()][0]

    def probe_dtz(self, board):
        return self.answers[board.board_fen()][1]


def _local(answers) -> SyzygyTablebase:
    tb = SyzygyTablebase.__new__(SyzygyTablebase)
    tb.tables, tb.source, tb.identity = Tables(answers), "syzygy", "syzygy:test"
    return tb


def test_local_tables_read_the_halfmove_clock() -> None:
    """Review blocker: WDL assumes a fresh fifty-move count. A win needing more plies than the
    clock leaves is a cursed win; at 75 moves without a capture or pawn move the game is drawn and
    no table is asked."""

    board = chess.Board("8/8/8/4k3/8/8/6Q1/7K w - - 0 1")
    tb = _local({board.board_fen(): (2, 19)})
    assert tb.category(board) == "win"
    board.halfmove_clock = 90  # 90 + 19 > 100
    assert tb.category(board) == "cursed-win"
    board.halfmove_clock = 150
    assert tb.category(board) == "draw" and len(tb.tables.asked) == 2  # the 75-move rule, unasked
    losing = chess.Board("8/8/8/4k3/8/8/6Q1/7K b - - 95 1")
    tb = _local({losing.board_fen(): (-2, -12)})
    assert tb.category(losing) == "blessed-loss"


def test_a_kept_context_is_served_while_another_is_built(tmp_path) -> None:
    """Review: a kept context does not wait for any build in progress."""

    table = Jobs(tmp_path, slot()[0], analyse=stub, queue_limit=3, check=accept)
    table.recover()
    server = serve(table, VIEWER, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        _, _, body = post(port, {"pgn": RATED})
        jid = json.loads(body)["id"]
        call(port, "GET", f"/api/games/{jid}/context")  # built and kept
        with server._context_guard:  # as if another game held the builders
            code, _, body = call(port, "GET", f"/api/games/{jid}/context")
        assert code == 200 and json.loads(body)["format"] == "calliope_context_v1"
    finally:
        server.shutdown()
        server.server_close()
