"""UX-2, UX-3 (viewer): a move in Korean words, the key moments and the ply a game opens at, the
citation chips' short labels, and importing a game from Chess.com or Lichess (a fake fetch)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


@pytest.fixture(scope="module")
def out():
    run = subprocess.run([NODE, str(ROOT / "tests/viewer/check_ux.js"), str(ROOT / "viewer/index.html")],
                         capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_a_move_in_words(out) -> None:
    assert out["san"] == [
        "흑 나이트가 f7의 기물을 잡음",
        "백 룩이 e8의 기물을 잡음, 체크메이트",
        "백 폰이 e4로 이동",
        "백 퀸이 h6으로 이동",
        "흑 e파일 폰이 d5의 기물을 잡음",
        "백 킹 쪽으로 캐슬링",
        "흑 퀸 쪽으로 캐슬링, 체크",
        "백 폰이 e8로 이동, 퀸으로 프로모션, 체크",
        "흑 폰이 a1로 이동, 나이트로 프로모션",
        "흑 비숍이 g7로 이동",
        "나이트가 f3으로 이동",
        "",
    ]


def test_the_engines_verdict_in_korean_and_the_players_errors(out) -> None:
    # the badge names the grade; only a label's meaning is said again in words
    assert out["verdicts"] == [
        "",
        "결정적인 순간에 찾은 좋은 수입니다.",
        "상대의 실수를 응징할 기회를 놓쳤습니다.",
        "",
        "",
    ]
    assert [(c["sym"], c["n"]) for c in out["counts"]] == [("??", 1), ("?", 0), ("?!", 2)]
    # the labels and the undecided only when they occurred
    assert [(c["sym"], c["n"]) for c in out["countsAll"]] == [("??", 0), ("?", 1), ("?!", 0), ("!!", 1), ("…", 2)]


def test_which_of_two_pieces_moved(out) -> None:
    assert out["sanFrom"] == ["백 a파일 룩이 c1로 이동", "흑 1랭크 룩이 e2로 이동", "백 h4 퀸이 e1로 이동"]


def test_the_servers_input_errors_in_korean(out) -> None:
    assert out["errors"] == ["기보에 수가 없습니다.", "PGN을 읽을 수 없습니다. 형식을 확인해 주세요.",
                             "수 범위가 대국의 수를 벗어났습니다.", "AI 해설 생성기가 활성화되지 않았습니다."]  # fmt: skip


def test_key_moments_and_the_opening_ply(out) -> None:
    assert out["keys"] == [
        {"ply": 2, "title": "1...e5", "kind": "mistake", "ai": False},
        {"ply": 3, "title": "2.Qh5", "kind": "great", "ai": True},
    ]
    assert [k["ai"] for k in out["keysNoAi"]] == [False, False]
    # the start position (owner, 2026-12-04), else the first ply of a partial analysis
    assert out["opening"] == [0, 3, 0]


def test_chip_labels_shorten_server_codes_only(out) -> None:
    assert out["chips"] == ["p1", "s1·score", "c3·claim", "x.y"]


def test_the_import_box(out) -> None:
    q = out["queries"]
    assert q[0] == {"site": "chesscom", "user": "hikaru"}
    assert q[1] == {"site": "chesscom", "user": "hikaru"}
    assert q[2] == q[3] == {"site": "lichess", "id": "q7ZvsdUF"}
    assert all("error" in x for x in q[4:])
    assert "링크" in q[4]["error"] and "아이디" in q[5]["error"]


def test_chess_com_recent_games_and_a_lichess_game(out) -> None:
    # newest first, the last two months only, variants left out, the result from the players' results
    assert out["recent"] == [
        ["alice", "bob", "1-0", "2025.12.03", "블리츠"],
        ["dave", "alice", "½-½", "2025.11.01", "블리츠"],
    ]
    assert out["lichess"].startswith('[Event "L"]')
    assert "찾을 수 없습니다" in out["missing"]
    assert not any("/2026/10" in c for c in out["calls"])
    assert any(c.startswith("https://lichess.org/game/export/q7ZvsdUF?clocks=false") for c in out["calls"])
