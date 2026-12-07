"""PX-D P1: the selection (§2), the packet (§4) and the writer's handling of answers, without an API."""

from __future__ import annotations

import io
import itertools
import json
import re
from types import SimpleNamespace

import chess
import chess.pgn

from tools.positional.index import Index, build
from tools.positional.packet import MAX_CARDS, SPACING, Position, candidates, position_text, select
from tools.positional.writer import parse, recorded, write

MOVES = ("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 "
         "10. d4 Nbd7 11. Nbd2 Bb7 12. Bc2 Re8 13. Nf1 Bf8 14. Ng3 g6 15. a4 c5 16. d5 c4 17. Bg5 h6 "
         "18. Be3 Nc5 19. Qd2 h5 20. Bg5 Be7 21. Ra3 Nh7 22. Bh6 Bf6 23. Rf1 Qe7 24. Kh1 Bg5")  # fmt: skip

# the same game by another move order: its positions match MOVES from ply 10, its line does not (§21)
TRANSPOSED = MOVES.replace("3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7", "3. Bb5 Nf6 4. O-O a6 5. Ba4 Be7")


def _result(evals: dict[int, int] | None = None) -> dict:
    game = chess.pgn.read_game(io.StringIO(MOVES))
    board = game.board()
    plies = []
    for i, move in enumerate(game.mainline_moves(), 1):
        before = board.fen()
        san = board.san(move)
        board.push(move)
        cp = (evals or {}).get(i, 20)
        plies.append({"ply": i, "san": san, "fen_before": before, "fen_after": board.fen(),
                      "evaluation": {"played": {"cp": cp}, "best_move": {"san": f"best{i}"}}})  # fmt: skip
    return {"game": {"headers": {"white": "W", "black": "B", "white_rating": 800, "black_rating": 790}},
            "plies": plies}  # fmt: skip


CONTEXT = {
    "openings": [
        {"eco": "C60", "name": "Ruy Lopez", "ply": 5},
        {"eco": "C84", "name": "Ruy Lopez: Closed", "ply": 10},
    ]
}


def test_candidates_start_after_the_book_and_leave_decided_positions_out():
    cands = candidates(_result({15: 650, 16: -501}), CONTEXT)
    plies = [c.ply for c in cands]
    assert plies[0] == 11 and 15 not in plies and 16 not in plies
    first = cands[0]
    assert first.opening["name"] == "Ruy Lopez: Closed" and first.opening["in_book"]
    assert first.best == "best12"  # the engine's best move in the position, read from the next ply
    assert next(c for c in cands if c.ply == 30).opening["in_book"] is False


def test_select_spacing_nearest_and_cap():
    cands = candidates(_result(), CONTEXT)
    nearest = {c.ply: float(100 - c.ply % 7) for c in cands}
    chosen = select(cands, nearest)
    plies = [p.ply for p in chosen]
    assert plies[0] == 11 and chosen[0].first
    assert all(b - a >= SPACING for a, b in itertools.pairwise(plies))
    assert len(plies) <= MAX_CARDS
    window = [c.ply for c in cands if plies[0] + SPACING <= c.ply < plies[0] + 2 * SPACING]
    assert plies[1] == min(window, key=lambda p: (nearest[p], p))
    assert [p.ply for p in select(cands, {c.ply: None for c in cands})] == [11]


def test_the_packet_holds_nothing_after_the_position():
    result = _result()
    pos = next(c for c in candidates(result, CONTEXT) if c.ply == 20)
    text = position_text(pos)
    later = [p["san"] for p in result["plies"][20:]]
    assert pos.san == "10...Nbd7" and "Nbd2" in later
    # the moves as moves (numbered); "Be7" alone is also how the relations name a bishop on e7
    for p in result["plies"][20:]:
        n = (p["ply"] + 1) // 2
        numbered = f"{n}.{p['san']}" if p["ply"] % 2 else f"{n}...{p['san']}"
        assert numbered not in text, numbered
    assert (
        "Nbd2" not in text and "best12" not in text and "best21" not in text
    )  # §16: no best move either
    assert "Ruy Lopez: Closed" in text and "References: none." in text
    assert "Pieces and pawns under attack" in text and "White king g1" in text


def test_recorded_facts_name_what_is_not_in_the_packet():
    pos = Position(
        ply=20,
        fen=chess.STARTING_FEN,
        san="10...Nbd7",
        evaluation={"cp": 0},
        best="Nd2",
        opening=None,
    )
    card = {"text": "Nd2 그리고 Qh5+ 와 O-O-O", "cites": ["R1"]}
    assert recorded(card, pos) == {  # §16: the engine's best move is no longer in the packet
        "cites_unknown": ["R1"],
        "san_not_in_packet": ["Nd2", "O-O-O", "Qh5"],
        "names_uncited": [],
    }


def test_parse_reads_fenced_and_bare_answers():
    assert parse('```json\n{"cards": [{"ply": 3, "text": "x"}]}\n```') == [{"ply": 3, "text": "x"}]
    assert parse('앞말 {"cards": []} 뒷말') == []


class _Client:
    """Answers a batch (§19) with the items scripted for its plies; a batch holding a ply scripted
    as broken gets a broken answer; a ply with no script gets no item."""

    def __init__(self, items: dict[int, dict], broken: set[int]):
        self.items, self.broken = items, broken
        self.batches: list[list[int]] = []

    def complete(self, messages, tools):
        plies = [int(x) for x in re.findall(r"## Position at ply (\d+)", messages[-1]["content"])]
        self.batches.append(plies)
        usage = {"input_tokens": 100, "output_tokens": 10, "cost": 0.001, "finish": "end_turn"}
        if self.broken & set(plies):
            return SimpleNamespace(message={"content": "{ not json"}, usage=usage)
        cards = [self.items[p] for p in plies if p in self.items]
        return SimpleNamespace(
            message={"content": json.dumps({"cards": cards}, ensure_ascii=False)}, usage=usage
        )


def test_write_keeps_cards_as_written_and_logs_the_rest(tmp_path):
    from tools.positional.writer import BATCH

    pgn = tmp_path / "ref.pgn"
    pgn.write_text(f'[White "A"]\n[Black "B"]\n[WhiteElo "2400"]\n[BlackElo "2300"]\n[Result "1-0"]\n\n{TRANSPOSED} 1-0\n\n',
                   encoding="utf-8")  # fmt: skip
    build([str(pgn)], tmp_path / "index.sqlite", floor=1800, workers=1)
    game = tmp_path / "game"
    game.mkdir()
    (game / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    (game / "context.json").write_text(json.dumps(CONTEXT), encoding="utf-8")
    dry = write(game, Index(tmp_path / "index.sqlite"), dry_run=True)
    chosen = dry["selection"]["chosen"]
    assert dry["state"] == "dry_run" and len(chosen) > BATCH  # §19: every position
    assert chosen == [c["ply"] for c in dry["selection"]["candidates"]]
    a, b, c, missing = chosen[0], chosen[1], chosen[BATCH], chosen[2]
    items = {p: {"ply": p, "text": f"{p} 국면", "cites": []} for p in chosen}
    items[a] = {"ply": a, "text": "Qh5+ 가 좋다", "cites": ["R1", "R9"]}
    items[b] = {"ply": b, "skip": "참고 대국 없음"}
    del items[missing]
    client = _Client(items, broken={c})
    out = write(game, Index(tmp_path / "index.sqlite"), client=client)
    # §21: a batch failed, so the run is partial: its cards kept, written again on the next start
    assert out["state"] == "partial" and out["usage"]["requests"] == -(-len(chosen) // BATCH)
    assert min(client.batches) == chosen[:BATCH]  # consecutive positions together
    card = next(x for x in out["cards"] if x["ply"] == a)
    assert card["text"] == "Qh5+ 가 좋다"  # kept as written (rev. 2)
    assert card["recorded"]["cites_unknown"] == ["R9"] and card["recorded"][
        "san_not_in_packet"
    ] == ["Qh5"]
    assert card["references"] and card["references"][0]["white"] == "A"
    assert {"ply": b, "reason": "참고 대국 없음"} in out["skipped"]
    assert {"ply": missing, "reason": "no item for the ply"} in out["invalid"]
    second = chosen[BATCH : 2 * BATCH]  # the broken answer costs its whole batch
    assert {x["ply"] for x in out["invalid"] if x["reason"].startswith("answer")} == set(second)
    assert {x["ply"] for x in out["cards"]} == set(chosen) - {b, missing} - set(second)


def test_a_reference_game_is_not_given_again_within_eight_plies():
    from tools.positional.packet import RECENT, assign

    positions = [Position(ply=p, fen=chess.STARTING_FEN, san="1.e4", evaluation=None, best=None, opening=None)
                 for p in (10, 11, 12, 18, 19)]  # fmt: skip
    ref = lambda game: {"game": game, "ply": 20, "moves": [], "distance": 1.0, "headers": {}}
    found = {p.ply: [ref(1), ref(2), ref(3)] for p in positions}
    assign(positions, found)
    given = {p.ply: [r["game"] for r in p.references] for p in positions}
    assert RECENT == 8
    assert given[10] == [1, 2, 3] and given[11] == [] and given[12] == []
    assert given[18] == [1, 2, 3] and given[19] == []  # eight plies on, the same games again


def test_the_game_itself_is_never_its_own_reference(tmp_path):
    """By its record (players, date) and, §21, by its moves: a copy with another date is left out."""

    pgn = tmp_path / "ref.pgn"
    one = '[White "W"]\n[Black "B"]\n[Date "2026.08.02"]\n[WhiteElo "2400"]\n[BlackElo "2300"]\n[Result "1-0"]\n\n{} 1-0\n\n'
    pgn.write_text(one.format(MOVES), encoding="utf-8")
    build([str(pgn)], tmp_path / "index.sqlite", floor=1800, workers=1)
    game = tmp_path / "game"
    game.mkdir()
    result = _result()
    (game / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (game / "context.json").write_text(json.dumps(CONTEXT), encoding="utf-8")
    cands = write(game, Index(tmp_path / "index.sqlite"), dry_run=True)["selection"]["candidates"]
    assert cands and all(c["nearest"] is None for c in cands)  # the same moves, another date
    result["game"]["headers"]["date"] = "2026.08.02"  # the same players and day: the same game
    (game / "result.json").write_text(json.dumps(result), encoding="utf-8")
    cands = write(game, Index(tmp_path / "index.sqlite"), dry_run=True)["selection"]["candidates"]
    assert cands and all(c["nearest"] is None for c in cands)


def test_the_relations_are_the_boards():
    from tools.positional.packet import relations

    board = chess.Board("6k1/1p3p2/p3p1pp/3q3P/6Q1/5PR1/4N1K1/8 b - - 0 30")
    text = relations(board)
    # §21: the g6 pawn is pinned by Qg4 on the g-file, so it cannot take h5
    assert "- White pawn h5: attacked by Qd5, pawn g6 (pinned: cannot take); defended by Qg4" in text
    assert "Pieces and pawns that nothing defends: White Ne2, Black pawn h6" in text
    assert (
        "Black pieces' reach (squares each attacks or can enter, own pieces excluded): Qd5 20"
        in text
    )
    assert "Black king g8 can move to (legal): g7, h7, f8, h8" in text
    pinned = relations(chess.Board("4k3/8/8/8/8/8/4R3/4K3 w - - 0 1"))
    assert "Pinned to their own king: none" in pinned
    pinned = relations(chess.Board("4k3/4r3/8/8/8/8/4B3/4K3 w - - 0 1"))
    assert "Pinned to their own king: White Be2" in pinned


def test_a_references_plies_name_their_piece_squares_and_captures():
    from tools.positional.packet import line_detailed

    board = chess.Board("r3k2r/1P6/8/3pP3/8/8/8/R3K2R w KQkq d6 0 1")
    ucis = ["e5d6", "e8g8", "b7b8q", "a8b8", "e1c1"]
    for uci in ucis:
        assert chess.Move.from_uci(uci) in board.legal_moves, uci
        board.push_uci(uci)
    start = chess.Board("r3k2r/1P6/8/3pP3/8/8/8/R3K2R w KQkq d6 0 1")
    text, after = line_detailed(start, ucis)
    assert text.splitlines() == [
        "  1.exd6 (White pawn e5→d6, takes the pawn)",  # en passant
        "  1...O-O (Black castles kingside)",
        "  2.b8=Q (White pawn b7→b8, promotes to a queen)",
        "  2...Raxb8 (Black rook a8→b8, takes the queen)",  # the f8 rook could take too
        "  3.O-O-O (White castles queenside)",
    ]
    assert after.fen() == board.fen()


def test_the_relations_say_whose_turn_it_is():
    from tools.positional.packet import relations

    text = relations(chess.Board("6k1/1p3p2/p3p1pp/3q3P/6Q1/5PR1/4N1K1/8 b - - 0 30"))
    assert text.splitlines()[0].startswith(
        "Black is to move: Black's next move comes first; a White piece"
    )


def test_one_pass_over_shared_engines_keeps_one_repeat_map(monkeypatch):
    """§21: two engines judge each position's candidates; the repeat rule runs over the whole game."""

    from tools.positional import filters
    from tools.positional.packet import assign

    calls = []
    monkeypatch.setattr(filters, "blunder", lambda engine, ref: calls.append((engine, ref["game"], ref["ply"])))
    positions = [Position(ply=p, fen=chess.STARTING_FEN, san="1.e4", evaluation=None, best=None, opening=None)
                 for p in range(10, 20)]  # fmt: skip
    ref = lambda game, ply: {"game": game, "ply": ply, "moves": [], "distance": 1.0, "headers": {}}
    found = {p.ply: [ref(g, p.ply) for g in range(1, 8)] for p in positions}
    assign(positions, found, ["e1", "e2"])
    given = {p.ply: [r["game"] for r in p.references] for p in positions}
    assert given[10] == [1, 2, 3, 4, 5] and given[11] == [6, 7] and given[14] == [] and given[18] == [1, 2, 3, 4, 5]
    assert {e for e, _, _ in calls} == {"e1", "e2"}
    assert len(calls) == len({(g, p) for _, g, p in calls})  # each (game, ply) judged once


def test_malformed_items_and_a_run_whose_every_request_failed(tmp_path):
    pgn = tmp_path / "ref.pgn"
    pgn.write_text(f'[White "A"]\n[Black "B"]\n[WhiteElo "2400"]\n[BlackElo "2300"]\n[Result "1-0"]\n\n{MOVES} 1-0\n\n',
                   encoding="utf-8")  # fmt: skip
    build([str(pgn)], tmp_path / "index.sqlite", floor=1800, workers=1)
    game = tmp_path / "game"
    game.mkdir()
    (game / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    (game / "context.json").write_text(json.dumps(CONTEXT), encoding="utf-8")
    chosen = write(game, Index(tmp_path / "index.sqlite"), dry_run=True)["selection"]["chosen"]
    items = {p: {"ply": p, "text": f"{p} 국면", "cites": []} for p in chosen}
    items[chosen[0]] = {"ply": chosen[0], "text": 123, "cites": []}
    items[chosen[1]] = {"ply": chosen[1], "text": "카드", "cites": "R1"}
    items[chosen[2]] = {"ply": True, "text": "ply가 참", "cites": []}
    out = write(game, Index(tmp_path / "index.sqlite"), client=_Client(items, broken=set()))
    bad = {x["ply"] for x in out["invalid"]}
    assert {chosen[0], chosen[1], chosen[2]} <= bad and len(out["cards"]) == len(chosen) - 3
    assert out["state"] == "done"  # bad items, not failed requests

    class Down:
        def complete(self, messages, tools):
            raise OSError("529 overloaded")

    out = write(game, Index(tmp_path / "index.sqlite"), client=Down())
    assert out["state"] == "failed" and not out["cards"]


def test_the_packet_names_no_player_and_the_book_is_found_without_a_context(tmp_path):
    from calliope.server.context import opening_marks

    pgn = tmp_path / "ref.pgn"
    pgn.write_text(f'[White "A"]\n[Black "B"]\n[WhiteElo "2400"]\n[BlackElo "2300"]\n[Result "1-0"]\n\n{MOVES} 1-0\n\n',
                   encoding="utf-8")  # fmt: skip
    build([str(pgn)], tmp_path / "index.sqlite", floor=1800, workers=1)
    game = tmp_path / "game"
    game.mkdir()
    result = _result()
    (game / "result.json").write_text(json.dumps(result), encoding="utf-8")
    dry = write(game, Index(tmp_path / "index.sqlite"), dry_run=True)  # no context.json yet
    plies = result["plies"]
    marks = opening_marks([chess.Board(plies[0]["fen_before"])] + [chess.Board(p["fen_after"]) for p in plies])
    assert marks and min(dry["selection"]["chosen"]) > marks[-1]["ply"]  # §21: no card in the book
    assert "Game:" not in dry["packet"] and "800" not in dry["packet"].split("\n")[0]


def test_the_relations_mark_en_passant_and_pinned_pieces():
    from tools.positional.packet import relations

    text = relations(chess.Board("rnbqkbnr/ppp1pppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3"))
    assert "- Black pawn d5: attacked by pawn e5 (en passant); defended by Qd8" in text
    pinned = relations(chess.Board("4r2k/8/8/3b4/8/8/4N3/4K3 w - - 0 1"))
    assert "Pinned to their own king: White Ne2" in pinned and "Ne2 0 (pinned)" in pinned
    king = relations(chess.Board("7k/8/8/8/8/3p4/3K4/5b2 w - - 0 1"))
    assert "Black pawn d3: attacked by Kd2 (cannot take: defended)" in king


def test_references_are_labelled_by_position_and_a_neighbours_label_is_not_cited():
    """§22: in a batch, P15-R1 and P16-R1 are different games; a card keeps only its own."""

    from tools.positional.writer import own_cites

    ref = {"game": 1, "ply": 10, "moves": [], "distance": 1.0, "headers": {}}
    pos = Position(ply=15, fen=chess.STARTING_FEN, san="8.e4", evaluation=None, best=None, opening=None)
    pos.references = [ref, ref]
    assert own_cites(["P15-R2", "P16-R1", "R1", "P15-R3", 7], pos) == ["R2", "R1"]
    rec = recorded({"text": "", "cites": ["P15-R2", "P16-R1"]}, pos)
    assert rec["cites_unknown"] == ["P16-R1"]


def test_the_summary_states_castling_material_and_passed_pawns():
    """§23-§24: what v7 misread, computed and in Korean: castling from the game's moves, the material."""

    from tools.positional.packet import summary

    cands = candidates(_result(), CONTEXT)
    pos = next(c for c in cands if c.ply >= 16)
    text = summary(pos, chess.Board(pos.fen))
    assert "- 백은 5.O-O로 킹사이드 캐슬링을 했다. 백 킹은 g1에 있다." in text
    assert "- 흑은 8...O-O로 킹사이드 캐슬링을 했다. 흑 킹은 g8에 있다." in text
    assert "- 기물 점수는 백 39점, 흑 39점이다. 점수는 같다. 양쪽 기물 구성이 같다." in text
    assert "- 지금까지 백은 잃은 기물이 없다. 흑은 잃은 기물이 없다." in text
    board = chess.Board("4k3/3p4/8/8/8/8/PP6/4K2N w - - 0 1")
    pos = Position(ply=40, fen=board.fen(), san="40.Kf1", evaluation=None, best=None, opening=None)
    text = summary(pos, board)
    assert "- 백은 캐슬링하지 않았다. 백 킹은 e1에 있고, 더는 캐슬링할 수 없다." in text
    assert "- 기물 점수는 백 5점, 흑 1점이다. 백이 4점 앞선다. 백은 나이트 1개와 폰 1개가 더 많다." in text
    assert "흑은 퀸 1개와 룩 2개와 비숍 2개와 나이트 2개와 폰 7개를 잃었다." in text
    assert "- 통과 폰: 백 a2, b2, 흑 d7." in text and "- 양쪽 퀸이 모두 없다." in text
    board = chess.Board("1N4k1/5p2/p3p2p/1p4pP/6R1/5PK1/2r5/8 b - - 5 36")
    pos = Position(ply=71, fen=board.fen(), san="36.Nb8", evaluation=None, best=None, opening=None)
    assert "흑이 1점 앞선다. 백은 나이트 1개가 더 많고, 흑은 폰 4개가 더 많다." in summary(pos, board)


def test_the_summary_names_the_last_two_plies_and_an_exchange():
    """§24: "no pieces exchanged" was said just after a rook exchange."""

    from tools.positional.packet import summary

    first = chess.Board("r2r2k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30")
    second = first.copy()
    second.push_san("Rxd8+")
    after = second.copy()
    after.push_san("Rxd8")
    pos = Position(ply=60, fen=after.fen(), san="30...Rxd8", evaluation=None, best=None, opening=None,
                   recent=[(first.fen(), "Rxd8+"), (second.fen(), "Rxd8")])  # fmt: skip
    text = summary(pos, after)
    assert "- 직전 수 30.Rxd8+: 백 룩 d1→d8, 흑 룩을 잡았다" in text
    assert "- 직전 수 30...Rxd8: 흑 룩 a8→d8, 백 룩을 잡았다" in text
    assert "- 직전 두 수로 룩끼리 교환됐다." in text
    assert "- 지금까지 백은 퀸 1개와 룩 2개와 비숍 2개와 나이트 2개와 폰 5개를 잃었다." in text
    quiet = Position(ply=59, fen=second.fen(), san="30.Rxd8+", evaluation=None, best=None, opening=None,
                     recent=[(first.fen(), "Rxd8+")])  # fmt: skip
    assert "교환됐다" not in summary(quiet, second)


def test_the_structure_lists_each_sides_pieces():
    """§24: since v8 the summary's material had the counts' name and replaced them."""

    from tools.positional.packet import structure

    text = structure(chess.Board("4k3/3p4/8/8/8/8/PP6/4K2N w - - 0 1"))
    assert "Material: White: 1 knight, 2 pawns (5 points); Black: 1 pawn (1 points)" in text
    assert "castling" not in text


def test_a_references_checks_are_spelled_out():
    from tools.positional.packet import line_detailed

    board = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
    text, _ = line_detailed(board, ["a1a8", "e8e7", "a8a7"])
    assert "1.Ra8+ (White rook a1→a8, check)" in text
    assert "2.Ra7+ (White rook a8→a7, check)" in text and "Ke7 (Black king e8→e7)" in text

