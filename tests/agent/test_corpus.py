"""The human commentary corpus (`tools/rx/corpus.py`): variations parsed and classed, games chosen
and imported under neutral headers with their hints outside the repository, the `corpus` set built
as Validation is."""

from __future__ import annotations

import io
import json

import chess
import chess.engine
import chess.pgn
import pytest

from tools.rx import corpus as rx_corpus
from tools.rx import manifest as rx_manifest

HEADERS = ('[Event "Rated rapid game"]\n[White "alice"]\n[Black "bob"]\n[Result "1-0"]\n'
           '[Annotator "https://lichess.org/@/alice"]\n\n')  # fmt: skip
MOVES = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 1-0\n"


def _corpus(tmp_path, games: dict[str, tuple[str, list[dict]]]):
    """A corpus of `games`: clean PGN name → (PGN, its comment records)."""

    (tmp_path / "clean_pgn").mkdir(parents=True)
    (tmp_path / "extracted").mkdir()
    lines = []
    for name, (pgn, recs) in games.items():
        (tmp_path / "clean_pgn" / name).write_text(pgn, encoding="utf-8")
        for rec in recs:
            lines.append(json.dumps({"study_id": name.split("_")[0], "category": "en_player_annotated",
                                     "chapter": 1, "has_custom_fen": False,
                                     "clean_pgn": f"clean_pgn/{name}", "variations": []} | rec))  # fmt: skip
    (tmp_path / "extracted" / "comments.jsonl").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return tmp_path


def _fen(sans: list[str]) -> str:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board.fen()


# -- lines ----------------------------------------------------------------------------------------


def test_a_variation_is_its_main_line_without_comments_or_sublines() -> None:
    fen = _fen(["e4", "e5"])
    moves = rx_corpus.parse_line(fen, "2.Nf3 {develops} Nc6 (2...d6 3.d4) 3.Bb5!? $1 a6 junk 4.Ba4")
    assert len(moves) == 4  # Nf3 Nc6 Bb5 a6; "junk" stops the line
    assert moves[0] == chess.Move.from_uci("g1f3") and moves[3] == chess.Move.from_uci("a7a6")


def test_measure_counts_captures_checks_mate_and_the_movers_material() -> None:
    fen = _fen(["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"])
    m = rx_corpus.measure(fen, rx_corpus.parse_line(fen, "4.Qxf7#"))
    assert m == {"plies": 1, "captures": 1, "checks": 1, "mate": True, "material": 1}


class _Engine:
    """An engine whose best move is fixed and whose score favours one move after it."""

    def __init__(self, best: chess.Move, good: chess.Move):
        self.best, self.good = best, good

    def analyse(self, board, limit, multipv=None):
        if multipv:
            return [{"pv": [self.best]}]
        last = board.peek()
        cp = 100 if last == self.good else -100
        return {"score": chess.engine.PovScore(chess.engine.Cp(cp), not board.turn)}


def test_an_alternative_is_classed_against_the_games_move_and_ranked() -> None:
    game = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "g1f3", "b8c6")]
    rec = {
        "study_id": "s",
        "category": "c",
        "chapter": 1,
        "ply": 3,
        "fen_before": _fen(["e4", "e5"]),
    }
    d4 = chess.Move.from_uci("d2d4")
    better = rx_corpus.classify(rec, [d4], game, _Engine(d4, d4), 10)
    assert better["kind"] == "alternative" and better["against_game"] == "better"
    assert better["rank"] == "top1" and better["gap_cp"] == 200
    worse = rx_corpus.classify(rec, [d4], game, _Engine(game[2], game[2]), 10)
    assert worse["against_game"] == "worse" and worse["rank"] == "outside"


def test_a_continuation_names_where_it_leaves_the_game_and_whose_move_that_is() -> None:
    game = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5")]
    rec = {
        "study_id": "s",
        "category": "c",
        "chapter": 1,
        "ply": 3,
        "fen_before": _fen(["e4", "e5"]),
    }
    reply = rx_corpus.parse_line(rec["fen_before"], "2.Nf3 d6")
    out = rx_corpus.classify(rec, reply, game, None, 10)
    assert out["kind"] == "continuation" and out["leaves_at"] == 1 and out["leaver"] == "reply"
    mover = rx_corpus.parse_line(rec["fen_before"], "2.Nf3 Nc6 3.Bc4")
    assert rx_corpus.classify(rec, mover, game, None, 10)["leaver"] == "mover"
    same = rx_corpus.parse_line(rec["fen_before"], "2.Nf3 Nc6")
    assert rx_corpus.classify(rec, same, game, None, 10)["leaver"] is None


def test_the_summary_holds_shares_and_no_text() -> None:
    rows = [{"kind": "alternative", "against_game": "worse", "rank": "outside", "study": "s",
             "chapter": 1, "ply": 3, "plies": 9, "captures": 2, "checks": 1, "mate": True,
             "material": -3, "category": "c"},
            {"kind": "continuation", "leaver": "reply", "study": "s", "chapter": 1, "ply": 5,
             "plies": 2, "captures": 0, "checks": 0, "mate": False, "material": 0, "category": "c"}]  # fmt: skip
    out = rx_corpus.summary(rows)
    assert out["alternative_worse"] == "1 of 1 (100%)" and out["plies_over_8"] == "1 of 2 (50%)"
    assert out["continuation_leaver"] == {"reply": 1} and out["moves_commented"] == 2


# -- the set ---------------------------------------------------------------------------------------


def test_candidates_need_length_and_comments_and_skip_a_repeated_game(tmp_path) -> None:
    long_moves = " ".join(f"{i}. Nf3 Nf6 {i + 1}. Ng1 Ng8" for i in range(1, 40, 2)) + " *\n"
    recs = [{"ply": p, "move_san": "Nf3", "comment": "x"} for p in (1, 3, 5, 7)]
    corpus = _corpus(tmp_path, {"aa_ch01.pgn": (HEADERS + long_moves, recs),
                                "aa_ch02.pgn": (HEADERS + long_moves, recs),  # the same moves
                                "bb_ch01.pgn": (HEADERS + MOVES, recs),  # too short
                                "cc_ch01.pgn": (HEADERS + long_moves.replace("1. Nf3", "1. Nc3")
                                                .replace("2. Ng1", "2. Nb1"), recs[:3])})  # fmt: skip
    cands = rx_corpus.candidates(corpus)
    assert [c["name"] for c in cands] == ["c-aa-ch01"]
    assert cands[0]["owner"] == "white" and cands[0]["commented"] == 4


def test_select_caps_each_study() -> None:
    cands = [
        {"name": f"c-{s}-{i}", "study": s} for s, i in (("a", 1), ("a", 2), ("a", 3), ("b", 1))
    ]
    assert [c["name"] for c in rx_corpus.select(cands, 3, 2)] == ["c-a-1", "c-a-2", "c-b-1"]


def test_the_owner_is_the_annotating_player_when_the_study_names_one() -> None:
    headers = chess.pgn.read_game(io.StringIO(HEADERS + MOVES)).headers
    assert rx_corpus.owner_of(headers) == "white"
    headers["Annotator"] = "https://lichess.org/@/someone"
    assert rx_corpus.owner_of(headers) is None


def test_import_writes_neutral_pgns_and_hints_outside(tmp_path) -> None:
    recs = [{"ply": 3, "move_san": "Nf3", "comment": "the plan", "variations": ["2.Bc4"]}]
    corpus = _corpus(tmp_path / "corpus", {"aa_ch01.pgn": (HEADERS + MOVES, recs)})
    pgns, hints = tmp_path / "pgns", tmp_path / "hints"
    [entry] = rx_corpus.import_games(["c-aa-ch01"], corpus, pgns, hints)
    pgn = (pgns / "c-aa-ch01.pgn").read_text(encoding="utf-8")
    assert "alice" not in pgn and "lichess" not in pgn and '[White "White"]' in pgn
    assert (
        entry["uci_sha256"]
        == rx_manifest.uci_digest(HEADERS + MOVES)
        == rx_manifest.uci_digest(pgn)
    )
    hint = json.loads((hints / "c-aa-ch01.json").read_text(encoding="utf-8"))
    assert hint["comments"] == [
        {"ply": 3, "move": "Nf3", "comment": "the plan", "variations": ["2.Bc4"]}
    ]
    with pytest.raises(SystemExit, match="no such game"):
        rx_corpus.import_games(["c-zz-ch09"], corpus, pgns, hints)


def test_the_corpus_set_is_built_as_validation_with_its_moments(tmp_path, monkeypatch) -> None:
    pgns = tmp_path / "pgns"
    pgns.mkdir()
    (pgns / "c-aa-ch01.pgn").write_text(MOVES, encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    monkeypatch.setattr(rx_manifest, "MANIFEST", manifest)
    monkeypatch.setattr(rx_manifest, "RX_DATA", tmp_path)
    monkeypatch.setattr(rx_manifest, "CORPUS", (("c-aa-ch01", "white"),))
    seen = {}

    def fake_base(set_name, games, base, engine, on_game=None):
        seen["set"], seen["games"] = set_name, [name for name, _ in games]
        slots = [{"ply": 5, "move": "3.Bb5"}, {"ply": 7, "move": "4.Ba4"}]
        return {"ids": {"c-aa-ch01": "g-1"}, "moments": {"c-aa-ch01": {"moments": slots}}}

    monkeypatch.setattr(rx_manifest, "build_base", fake_base)
    monkeypatch.setattr(rx_manifest, "seal", lambda base, set_name: {})
    doc = rx_manifest.build(["corpus"], pgns, "stockfish", out=io.StringIO())
    [entry] = doc["sets"]["corpus"]
    assert seen == {"set": "corpus", "games": ["c-aa-ch01"]}
    assert entry["moments"] == [5, 7] and entry["owner"] == "white" and entry["game_id"] == "g-1"
    assert entry["uci_sha256"] == rx_manifest.uci_digest(MOVES)
    assert "corpus" in rx_manifest.CHOSEN_SETS and "corpus" not in rx_manifest.TEST_SETS


def test_moment_hints_give_the_comments_on_and_beside_each_moment(tmp_path) -> None:
    hints = tmp_path / "hints"
    hints.mkdir()
    comments = [{"ply": p, "move": "m", "comment": f"on {p}", "variations": []} for p in (4, 9, 12)]
    (hints / "c-aa-ch01.json").write_text(json.dumps({"comments": comments}), encoding="utf-8")
    entries = [{"name": "c-aa-ch01", "moments": [5, 12]}, {"name": "c-bb-ch01", "moments": [3]}]
    rows = rx_corpus.moment_hints(entries, hints)
    assert [(r["game"], r["ply"], r["commented"]) for r in rows] == [
        ("c-aa-ch01", 5, False), ("c-aa-ch01", 12, True), ("c-bb-ch01", 3, False)]  # fmt: skip
    assert [c["ply"] for c in rows[0]["comments"]] == [4] and rows[2]["comments"] == []


def test_lines_write_each_row_and_resume_from_the_file(tmp_path, monkeypatch) -> None:
    recs = [{"ply": 3, "move_san": "Nf3", "fen_before": _fen(["e4", "e5"]),
             "variations": ["2.Nf3 d6", "2.Nf3 Nc6 3.Bc4"]}]  # fmt: skip
    corpus = _corpus(tmp_path / "corpus", {"aa_ch01.pgn": (MOVES, recs)})

    class _Popen:
        def quit(self):
            pass

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda path: _Popen())
    out = tmp_path / "lines.jsonl"
    rows = rx_corpus.lines(corpus, 10, "e", out, progress=io.StringIO())
    assert [r["leaver"] for r in rows] == ["reply", "mover"] and [r["index"] for r in rows] == [
        0,
        1,
    ]
    first = out.read_text(encoding="utf-8").splitlines()[0]
    out.write_text(first + "\n", encoding="utf-8")  # a run stopped after the first variation
    calls = []

    def fake(*args):
        calls.append(args)
        return {"leaver": "x", "study": "aa", "chapter": 1, "ply": 3}

    monkeypatch.setattr(rx_corpus, "classify", fake)
    again = rx_corpus.lines(corpus, 10, "e", out, progress=io.StringIO())
    assert len(calls) == 1 and [r["leaver"] for r in again] == ["reply", "x"]
    assert len(out.read_text(encoding="utf-8").splitlines()) == 2
