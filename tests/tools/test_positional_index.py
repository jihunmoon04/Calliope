"""PX-D P0: the reference index's build and query (§3.1–§3.3) on hand-made games."""

from __future__ import annotations

import chess
import chess.pgn

from tools.positional.index import (
    Index,
    _lenient,
    build,
    counts,
    distance,
    features,
    kept,
    pack_pieces,
    reference_board,
    unpack_pieces,
)

RUY = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 11. Nbd2 Bb7"
QGD = "1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 5. e3 O-O 6. Nf3 h6 7. Bh4 b6 8. cxd5 Nxd5 9. Bxe7 Qxe7 10. Nxd5 exd5 11. Bd3 c5"


def _pgn(
    white: str,
    black: str,
    welo: int,
    belo: int,
    moves: str,
    result: str = "1-0",
    date: str = "2025.01.01",
) -> str:
    return (f'[Event "Test"]\n[Date "{date}"]\n[White "{white}"]\n[Black "{black}"]\n[WhiteElo "{welo}"]\n'
            f'[BlackElo "{belo}"]\n[Result "{result}"]\n[GameURL "https://example.org/{white}"]\n\n{moves} {result}\n\n')  # fmt: skip


def _board(moves: str, plies: int) -> chess.Board:
    import io

    game = chess.pgn.read_game(io.StringIO(moves))
    board = game.board()
    for move in list(game.mainline_moves())[:plies]:
        board.push(move)
    return board


def _index(tmp_path, *games: str) -> Index:
    a = tmp_path / "a.pgn"
    a.write_text("".join(games), encoding="utf-8")
    build([str(a)], tmp_path / "index.sqlite", floor=1800, workers=1)
    return Index(tmp_path / "index.sqlite")


def test_pieces_round_trip_and_sampling():
    board = _board(RUY, 20)
    f = features(board)
    assert unpack_pieces(pack_pieces(f["pieces"]), counts(board)) == f["pieces"]
    assert [p for p in range(12, 22) if kept(p)] == [12, 13, 16, 17, 20, 21]


def test_distance_parts():
    a = features(chess.Board())
    b = chess.Board()
    b.push_san("e4")
    assert distance(a, a) == 0
    assert distance(a, features(b)) == 2 * 1.5 * 2  # e2 and e4 differ, a central file


def test_lenient_material_names_the_changed_colour():
    cs = counts(chess.Board())
    steps = {(c, changed) for c, _, changed in _lenient(cs)}
    fewer_white = (7,) + cs[1:]
    assert (fewer_white, "white") in steps
    fewer_black = cs[:5] + (7,) + cs[6:]
    assert (fewer_black, "black") in steps
    knight_to_bishop = (cs[0], 1, 3) + cs[3:]
    assert any(c == knight_to_bishop for c, _ in steps)


def test_query_one_position_a_game_and_floor(tmp_path):
    ix = _index(tmp_path, _pgn("A", "B", 2400, 2300, RUY), _pgn("C", "D", 1900, 1850, RUY + " 12. a3", date="2025.02.01"),
                _pgn("E", "F", 1500, 2500, RUY), _pgn("G", "H", 2100, 2200, QGD, "0-1"))  # fmt: skip
    assert ix.meta["games"] == 3  # E-F is under the build floor
    q = _board(RUY, 20).fen()
    found = ix.query(q, floor=1800)
    games = [r["headers"]["White"] for r in found["references"]]
    assert games.count("A") <= 1 and "E" not in games
    # A and C share the line up to the matched ply: only the higher rated is kept (§3.3, filter 2)
    assert "A" in games and "C" not in games
    top = found["references"][0]
    assert top["distance"] == 0 and top["ply"] == 20 and reference_board(top).fen() == q
    assert ix.query(q, floor=2350)["references"] == []


def test_query_excludes_held_out_games(tmp_path):
    ix = _index(tmp_path, _pgn("A", "B", 2400, 2300, RUY))
    q = _board(RUY, 20).fen()
    assert ix.query(q, floor=1800, exclude={("A", "B", "2025.01.01")})["references"] == []


def test_lenient_material_finds_a_pawn_down_position(tmp_path):
    ix = _index(tmp_path, _pgn("A", "B", 2400, 2300, QGD))
    board = _board(QGD, 20)
    board.remove_piece_at(chess.A2)  # White a pawn down: no exact material in the index
    found = ix.query(board.fen(), floor=1800)
    assert found["exact_games"] == 0
    assert found["references"] and found["references"][0]["stage"] == "lenient"
    assert found["references"][0]["distance"] >= 4
    assert ix.query(board.fen(), floor=1800, lenient=False)["references"] == []


class _Engine:
    """Every position 0, except those in `bad` (fens), where the side to move stands `bad[fen]`."""

    def __init__(self, bad: dict[str, int]):
        self.bad = bad

    def analyse(self, board, limit, **_):
        import chess.engine

        return {
            "score": chess.engine.PovScore(
                chess.engine.Cp(self.bad.get(board.fen(), 0)), board.turn
            )
        }


def test_blunder_filter_reads_only_the_reference_sides_moves(tmp_path):
    from tools.positional.filters import blunder

    ix = _index(tmp_path, _pgn("A", "B", 2400, 2300, RUY + " 12. a3 c5 13. d5 c4 14. Nf1 Nc5"))
    ref = ix.query(_board(RUY, 16).fen(), floor=1800)["references"][0]
    assert ref["ply"] == 16 and blunder(_Engine({}), ref) is None
    after_own = _board(
        RUY + " 12. a3 c5 13. d5 c4 14. Nf1 Nc5", 17
    ).fen()  # after the side's first move
    assert blunder(_Engine({after_own: 500}), ref) == {"at": 0, "move": "h3", "loss": 500}
    # the opponent's second move gives the side 500, which it keeps: not the side's blunder
    line = RUY + " 12. a3 c5 13. d5 c4 14. Nf1 Nc5"
    kept = {_board(line, p).fen(): (500 if p % 2 == 0 else -500) for p in range(18, 27)}
    assert blunder(_Engine(kept), ref) is None
    # the same advantage thrown away by the side's next move is
    thrown = {**kept, _board(line, 19).fen(): 0}
    assert blunder(_Engine(thrown), ref) == {"at": 2, "move": "d4", "loss": 500}


def test_a_record_with_an_illegal_move_is_left_out(tmp_path):
    ix = _index(
        tmp_path, _pgn("A", "B", 2400, 2300, RUY + " 12. Ke5"), _pgn("C", "D", 2400, 2300, QGD)
    )
    assert ix.meta["games"] == 1
