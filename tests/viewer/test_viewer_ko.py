"""KO-1, KO-2: the code commentary in Korean (phrases_en_v1 read back in the viewer) and the one
line every analysed move opens with."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import chess
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "viewer"))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
EN = ROOT / "src/calliope/reasoning/render/phrases/en.toml"
SLOT = re.compile(r"\{([a-z_]+)")
ENGLISH = re.compile(r"\b(the|and|move|moves|engine|line|piece|check|mate|it|is|was|by|on|at|of)\b", re.I)


def _ply(board: chess.Board, ply: int, san: str, **fields) -> dict:
    before = board.fen()
    move = board.parse_san(san)
    record = {"ply": ply, "san": board.san(move), "uci": move.uci(), "fen_before": before,
              "status": "decided", "grade": "good", "label": None, "segments": [], "claims": []}  # fmt: skip
    board.push(move)
    record["fen_after"] = board.fen()
    record.update(fields)
    return record


def _ev(played: int, best: int, best_san: str, best_uci: str, loss: int = 0) -> dict:
    return {"played": {"cp": played}, "best": {"cp": best}, "best_move": {"san": best_san, "uci": best_uci},
            "loss": loss}  # fmt: skip


def _synthetic() -> list[dict]:
    """A game whose moves each take one kind of lead, and a promotion with check."""

    b = chess.Board()
    claim = {"text": "It moves the bishop on g5 out of danger.", "source": "claim", "claim": "c1", "refs": []}
    check = {"text": "It gives check.", "source": "claim", "claim": "c2", "refs": []}
    plies = [
        _ply(b, 1, "e4", evaluation=_ev(30, 30, "e4", "e2e4")),  # the engine's move, on its own
        _ply(b, 2, "e5", evaluation=_ev(30, 30, "e5", "e7e5")),  # the AI's
        _ply(b, 3, "Nf3", evaluation=_ev(20, 25, "Nc3", "b1c3", loss=10)),  # near the best
        _ply(b, 4, "Nc6", evaluation=_ev(20, 20, "Nc6", "b8c6")),  # the AI's
        _ply(b, 5, "Bc4", evaluation=_ev(10, 40, "Bb5", "f1b5", loss=60)),  # the best named
        _ply(b, 6, "Bc5", evaluation=_ev(10, 10, "Bc5", "f8c5")),
        _ply(b, 7, "O-O", evaluation=_ev(30, 30, "O-O", "e1g1")),  # castling
        _ply(b, 8, "Nf6", evaluation=_ev(40, 40, "Nf6", "g8f6")),  # a stretch of three ...
        _ply(b, 9, "d3", evaluation=_ev(20, 60, "c3", "c2c3", loss=40)),
        _ply(b, 10, "d6", evaluation=_ev(-150, -150, "d6", "d7d6")),  # ... to here
        _ply(b, 11, "Bg5", evaluation=_ev(-150, -150, "Bg5", "c1g5"), segments=[claim],
             claims=[{"id": "c1", "template": "rescue_v1", "status": "supported", "rendered": True}]),
        _ply(b, 12, "h6", evaluation=_ev(-150, -150, "h6", "h7h6")),  # a followed-line note
        _ply(b, 13, "Bxf6", evaluation=_ev(-150, -150, "Bxf6", "g5f6"), segments=[check],
             claims=[{"id": "c2", "template": "forcing_v1", "status": "supported", "rendered": True}]),
        _ply(b, 14, "Qxf6", evaluation=_ev(-150, -150, "Qxf6", "d8f6")),  # a capture
    ]
    game = {"doc": {"plies": plies}, "ai": [2, 4], "notes": [[12, "앞서 본 수순대로 진행되었다 (7.Bxf6까지)."]]}
    p = chess.Board("8/P7/8/8/8/8/k7/4K3 w - - 0 1")
    promo = {"doc": {"plies": [_ply(p, 1, "a8=Q+", evaluation=_ev(900, 900, "a8=Q+", "a7a8q"))]}, "ai": [], "notes": []}
    return [game, promo]


def _run(tmp_path) -> dict:
    from test_viewer import _documents

    cases = {
        "documents": _documents(),
        "josa": [["16...h5", "은"], ["d7 비숍", "을"], ["나이트", "이"], ["13.b5", "으로"], ["−1.50", "으로"],
                 ["+0.27", "으로"], ["21.Ra1", "을"], ["63.h8=Q", "은"], ["O-O", "을"], ["d1 룩", "으로"]],
        "synthetic": _synthetic(),
        "context": {"format": "calliope_context_v1", "openings": [
            {"ply": 4, "eco": "B01", "name": "Scandinavian Defense: Mieses-Kotrč Variation"},
            {"ply": 6, "eco": "B01", "name": "Scandinavian Defense: Main Line"}],
            "tablebase": {"source": "lichess", "limit": 7, "marks": [
                {"ply": 91, "kind": "entry", "pieces": 7, "result": "draw"},
                {"ply": 116, "kind": "drop", "before": "black_win", "after": "draw", "keep": ["58...Qf8", "58...Qe5"]},
                {"ply": 127, "kind": "drop", "before": "draw", "after": "black_win", "keep": ["64.Kxh8"]},
                {"ply": 140, "kind": "drop", "before": "black_win", "after": "black_cursed", "keep": []}]}},
    }  # fmt: skip
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    run = subprocess.run([NODE, str(ROOT / "tests/viewer/check_ko.js"), str(ROOT / "viewer/index.html"), str(path)],
                         capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_korean_table_pairs_every_phrase_of_the_phrasebook(tmp_path) -> None:
    """Each phrases_en_v1 key has one Korean form beside its own English variant, and the Korean
    form fills no slot the English does not have."""

    book = tomllib.loads(EN.read_text(encoding="utf-8"))
    table = _run(tmp_path)["table"]
    assert set(table) == set(book)
    for name, entries in book.items():
        assert set(table[name]) == set(entries), name
        for key, variants in entries.items():
            assert len(variants) == 1, (name, key)  # one variant: read back without guessing
            en, ko = table[name][key]
            assert en == variants[0], (name, key)
            assert set(SLOT.findall(ko)) <= set(SLOT.findall(en)), (name, key, ko)
            assert not ENGLISH.search(re.sub(r"\{[^}]*\}", "", ko)), (name, key, ko)


def test_every_corpus_segment_reads_in_korean(tmp_path) -> None:
    """The corpus documents (every case of tests/results) have each segment told in Korean."""

    segments = _run(tmp_path)["segments"]
    assert len(segments) > 40
    unread = [s["en"] for s in segments if not s["read"]]
    assert unread == []
    for s in segments:
        assert not ENGLISH.search(s["ko"]), s
    by_en = {s["en"]: s["ko"] for s in segments}
    fork = next(ko for en, ko in by_en.items() if en.startswith("Through the fork"))
    assert "포크로," in fork


def test_every_phrase_reads_back(tmp_path) -> None:
    """Each phrase of the table, filled with sample values, is told in Korean without English."""

    phrases = _run(tmp_path)["phrases"]
    assert len(phrases) > 80
    for p in phrases:
        assert p["ko"], p
        assert not ENGLISH.search(p["ko"]), p
    scope = next(p for p in phrases if p["table"] == "scope" and p["key"] == "sentence")
    assert scope["ko"] == "근거: 깊이 12의 엔진 수순, 정적 교환 평가(SEE)로 판단한 기물 교환."
    gain = next(p for p in phrases if p["table"] == "material_gain_v3" and p["key"] == "sentence.capture")
    assert gain["ko"] == "13.Bxc6으로 f3 나이트를 얻는다(수순 전체의 순이득 최소 3점)."


def test_particles_follow_the_last_sound(tmp_path) -> None:
    assert _run(tmp_path)["josa"] == ["16...h5는", "d7 비숍을", "나이트가", "13.b5로", "−1.50으로",
                                      "+0.27로", "21.Ra1을", "63.h8=Q은", "O-O를", "d1 룩으로"]  # fmt: skip


def test_each_move_opens_with_one_line(tmp_path) -> None:
    """The AI's moves have no code lead; the others open with the note, the engine's claims, the
    board's account or the evaluation, quiet moves in a row as one stretch."""

    leads = _run(tmp_path)["leads"]
    assert leads["0:2"] is None and leads["0:4"] is None  # the AI wrote them
    assert (leads["0:1"]["kind"], leads["0:1"]["tag"]) == ("quiet", "자동 설명")
    assert leads["0:1"]["text"] == "엔진의 최선수와 같은 수다. 평가는 +0.30으로 형세는 비슷하다."
    assert leads["0:3"]["text"] == "엔진의 최선수 2.Nc3과 거의 차이가 없는 수다."
    assert leads["0:5"]["text"] == "엔진은 3.Bb5를 더 높게 봤다."
    assert leads["0:6"]["kind"] == "quiet"  # two quiet moves are not a stretch
    assert leads["0:7"]["text"] == "백이 킹 쪽으로 캐슬링했다."
    for ply in (8, 9, 10):
        lead = leads[f"0:{ply}"]
        assert (lead["kind"], lead["tag"], lead["from"], lead["to"]) == ("stretch", "구간 요약", 8, 10)
        assert lead["text"].startswith("4...Nf6부터 5...d6까지 3수 동안 평가는 +0.30에서 −1.50으로 흑 쪽으로 기울었다. "
                                       "그중 2수가 엔진의 최선수였다.")  # fmt: skip
    assert leads["0:9"]["text"].endswith(" 이 수에서는 엔진이 5.c3을 더 높게 봤다.")
    assert not leads["0:8"]["text"].endswith("봤다.")
    assert (leads["0:11"]["kind"], leads["0:11"]["segs"]) == ("claim", [0])
    assert leads["0:11"]["text"] == "g5 비숍을 위험에서 빼낸다."
    assert (leads["0:12"]["kind"], leads["0:12"]["tag"]) == ("note", "진행 참고")
    assert leads["0:13"]["text"] == "백 비숍이 f6의 나이트를 잡았다."  # a bare check claim yields to the board
    assert leads["0:14"]["text"] == "흑 퀸이 f6의 비숍을 잡았다."
    assert leads["1:1"]["text"] == "백 폰이 a8에서 퀸으로 승격하며 체크를 걸었다."


def test_every_move_has_the_same_rows(tmp_path) -> None:
    """UI-7: one evaluation row on every analysed move (the engine's move named, or 「엔진 최선수」,
    or the reason it was not judged), and the code's card built as the AI card is: its head first,
    then its sentence list."""

    out = _run(tmp_path)
    for row in out["rows"]:
        assert row.count('class="evalline"') == 1, row
    assert "엔진 최선수" in out["rows"][0] and "최선 <b>2.Nc3</b>" in out["rows"][2]
    assert out["rows"][-1].count('class="ev"') == 1 and "판정 보류" in out["rows"][-1]
    for card in (out["codeCard"], out["aiCard"]):
        head, sentences = card.index('<div class="ai-head">'), card.index('<ol class="ai-sentences">')
        assert head < sentences, card
    assert '<span class="tag code">자동 설명</span>' in out["codeCard"]
    assert 'class="seg claim"' in out["codeCard"]  # its board references kept


def test_prior_data_reads_as_its_source_says(tmp_path) -> None:
    """CX-1: an opening name with its family in Korean, the tablebase's entry and the moves that
    threw away a verdict, each tagged with its source."""

    out = _run(tmp_path)
    context = out["context"]
    assert context["4"] == context["5"] == [["오프닝", "스칸디나비안 디펜스: Mieses-Kotrč Variation (B01)"]]
    assert context["6"] == [["오프닝", "스칸디나비안 디펜스: Main Line (B01)"]]  # the move between keeps the name
    assert context["7"] == []  # past the last named move
    assert context["91"] == [["테이블베이스", "남은 기물이 7개라 테이블베이스로 결과가 정해진다: 무승부."]]
    assert context["116"] == [["테이블베이스", "이 수 전에는 흑 필승이었지만, 이 수 뒤에는 무승부다. "
                                            "58...Qf8 또는 58...Qe5를 두면 흑 필승을 지킬 수 있었다."]]  # fmt: skip
    assert context["127"] == [["테이블베이스", "이 수 전에는 무승부였지만, 이 수 뒤에는 흑 필승이다. "
                                            "64.Kxh8을 두면 무승부를 지킬 수 있었다."]]  # fmt: skip
    assert context["50"] == []
    assert context["140"] == [["테이블베이스", "이 수 전에는 흑 필승이었지만, 이 수 뒤에는 50수 규칙상 무승부(흑 우세)다."]]
    assert "<b>" not in out["escaped"] and "&lt;b&gt;" in out["escaped"]
    assert 'title="Syzygy 테이블베이스 (Lichess API)"' in out["contextBlock"] and "data-line tb-drop" in out["contextBlock"]
