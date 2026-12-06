"""AG-D §11 tests 6 and 7: the sentence check (S1–S6) and `submit_commentary` — an accepted
commentary stored with its resolved sources, a refused one leaving nothing."""

from __future__ import annotations

import json

import pytest
from agent_helpers import G1, GAME, session

from calliope.agent.sentences import Allowed, check_sentences, check_token, tokens

# -- S3: tokens and their rules -------------------------------------------------------------------


def test_the_tokens_of_korean_text() -> None:
    assert tokens("17...Rxe3로 백이 이긴다.") == ["17...Rxe3"]
    assert tokens("17. Ne3는 +0.38, Kd1은 −0.38이다.") == ["17. Ne3", "+0.38", "Kd1", "-0.38"]
    # AG-D AM2: dashes and minus signs read as `-`, full-width letters and digits as ASCII
    assert tokens("균형은 –2점, ３수, Ｍ３, ⁻1.00, 끝은 3.") == ["-2", "3", "M3", "-1.00", "3"]
    assert tokens("O-O 이후 e4, M3 또는 #3; 0-0과 Stockfish16") == [
        "O-O", "e4", "M3", "#3", "0-0", "Stockfish16"]  # fmt: skip
    assert tokens("17.Ne3. 그리고 0.385") == ["17.Ne3", "0.385"]


START = "rn2r3/p2p1k1p/b7/1pp2N2/8/2P5/P2N1PPP/R1B1KB1R w KQ - 3 17"  # g1014, before 17.Ne3


def _allowed() -> Allowed:
    a = Allowed()
    a.add_move("f5e3", START)  # 17.Ne3 (and its squares f5, e3, the move number 17)
    a.add_line("rn2r3/p2p1k1p/b7/1pp5/8/2P1N3/P2N1PPP/R1B1KB1R b KQ - 4 17", ["e8e3"])  # 17...Rxe3
    a.scores |= {933, -38}
    a.mates.add(3)
    a.integers |= {3, -3}
    return a


@pytest.mark.parametrize(
    ("token", "ok"),
    [
        ("17.Ne3", True), ("17. Ne3", True), ("Ne3", True), ("17...Ne3", False),
        ("18.Ne3", False), ("17...Rxe3", True), ("17.Rxe3", False), ("Nf3", False),
        ("e3", True), ("e4", False), ("+9.33", True), ("9.33", True), ("9.3", True),
        ("-9.33", False), ("-0.38", True), ("−0.38", True), ("0.38", False), ("0.385", False),
        ("M3", True), ("#3", True), ("M4", False), ("3", True), ("-3", True), ("+3", True),
        ("5", False), ("0-0", False), ("Stockfish16", False), ("Ne9", False), ("O-O", False),
        ("O-O+", False), ("Ne3+", False), ("Ne3#", False), ("Nxe3", False), ("17...Re3", False),
        ("17...Rxe3+", True), ("17...Rxe3#", False), ("17", True),
        ("+M3", True), ("-M3", False), ("-#3", False),  # the cited mate is White's (mate_white 3)
    ],
)  # fmt: skip
def test_each_token_rule(token: str, ok: bool) -> None:
    assert (check_token(token, _allowed()) is None) == ok, check_token(token, _allowed())


def test_blacks_mate_is_written_as_the_digest_writes_it() -> None:
    """The digest writes Black's mate `-M3` (`score_text`); S3 had no sign on a mate and refused
    it as "neither a move, a score, a mate, …" (agy diagnosis, 2026-12-04). A sign names the side
    that mates and must be the cited one; without a sign a mate is either side's, as before."""

    a = Allowed()
    a.mates.add(-3)  # Black mates in 3 (mate_white -3)
    for token in ("-M3", "−M3", "-#3", "M3", "#3"):
        assert check_token(token, a) is None, (token, check_token(token, a))
    for token in ("+M3", "-M2", "M2"):
        assert check_token(token, a) == f"the mate {token!r} is not cited", token
    assert tokens("엔진은 (-M3), 즉 −M3를 본다.") == ["-M3", "-M3"]
    ok = check_sentences("ko", [{"text": "엔진 라인에서 흑은 메이트한다(-M3).", "class": "sourced",
                                 "cites": ["p"]}], {"p": a})  # fmt: skip
    assert ok == []


def test_a_number_on_a_korean_counter_is_refused_with_a_hint() -> None:
    """`1순위`, `7랭크`, `3수 만에` are numbers to S3 (unchanged); their refusal carries a hint
    on writing them without digits (agy diagnosis, 2026-12-04). A bare number has none."""

    from calliope.agent.sentences import COUNTED_HINT

    a = Allowed()
    a.integers.add(2)
    problems = lambda text: check_sentences(
        "ko", [{"text": text, "class": "sourced", "cites": ["p"]}], {"p": a}
    )
    for text, token in (("엔진의 1순위는 다른 수였고 2점을 잃었다.", "1"),
                        ("룩이 7랭크로 들어가 2점을 얻는다.", "7"),
                        ("백은 3수 만에 이기고 2점을 얻는다.", "3"),
                        ("2번째 후보도 3 번째 후보도 2점이다.", "3")):  # fmt: skip
        found = problems(text)
        assert [(v["token"], v.get("hint")) for v in found] == [(token, COUNTED_HINT)], found
    plain = problems("백은 5점을 얻고 2점을 잃었다.")
    assert [(v["token"], "hint" in v) for v in plain] == [("5", False)]
    assert problems("엔진의 2순위 수다.") == []  # a cited number on a counter passes as before


def test_a_pawn_push_with_a_check_mark_is_a_move() -> None:
    """Review 2026-11-11 P4-7: `d7+` is a move, not a square, so a cited one passes; a bare `d7`
    stays a square (AG7-D §5), and the mark must hold."""

    a = Allowed()
    a.add_move("d6d7", "4k3/8/3P4/8/8/8/8/4K3 w - - 0 1")  # 1.d7+
    for token in ("d7+", "1.d7+", "d7", "1.d7", "d6"):
        assert check_token(token, a) is None, (token, check_token(token, a))
    assert check_token("d7#", a) is not None  # not a mate
    assert check_token("e7+", a) == "the move 'e7+' is not a move of the cited propositions"
    assert check_token("e7", a) == "the square 'e7' is not cited"


def test_capture_check_and_mate_marks_must_hold() -> None:
    """Review B2: `x`, `+` and `#` claim a capture, a check, a mate; they must hold."""

    a = Allowed()
    fools = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
    a.add_move("d8h4", fools)  # 2...Qh4#
    a.add_move("e1g1", "r3k2r/8/8/8/8/8/8/4K2R w Kkq - 0 1")  # O-O, then Rf1 gives no check
    assert check_token("2...Qh4#", a) is None and check_token("Qh4", a) is None
    assert check_token("Qh4+", a) is not None  # a mate is not written as a mere check
    assert check_token("Qxh4#", a) is not None
    assert check_token("O-O", a) is None and check_token("O-O+", a) is not None
    ends = check_sentences("ko", [{"text": "그 수는 17.", "class": "sourced", "cites": ["p"]}],
                           {"p": _allowed()})  # a lone move number reads as its integer (AM2)  # fmt: skip
    assert ends == []


def test_three_dots_without_a_number_write_a_move_of_blacks() -> None:
    """AG7-D §5: `...d6` is Black's move; the side holds with or without a number; one dot
    without a number is no move; a bare pawn push without number or dots stays a square."""

    a = Allowed()
    after_e4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    for uci in ("d7d6", "g8f6"):
        a.add_move(uci, after_e4)  # 1...d6, 1...Nf6
    a.add_move("e2e4", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")  # 1.e4
    a.add_move("d5e4", "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2")  # ...dxe4
    a.add_move("e8g8", "rnbqk2r/pppp1ppp/5n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 4 4")
    for token in ("...d6", "...Nf6", "1...d6", "1...Nf6", "d6", "1.e4", "e4", "...dxe4", "2...dxe4",
                  "...O-O", "4...O-O"):  # fmt: skip
        assert check_token(token, a) is None, (token, check_token(token, a))
    for token in ("...e4", "1...e4", "1.d6", ".d6", "...Nc6", "...d5", "...dxe4+", "...d6+",
                  "2.dxe4", "...O-O-O", "...O-O+"):  # fmt: skip
        assert check_token(token, a) is not None, token
    assert tokens("흑은 ...d6로 받았다.") == ["...d6"]
    ok = check_sentences("ko", [{"text": "흑은 ...d6로 e5를 지켰다.", "class": "sourced",
                                 "cites": ["p"]}], {"p": a})  # fmt: skip
    assert [v["token"] for v in ok] == ["e5"]  # the move passes; the uncited square does not


def test_a_sign_or_a_digit_does_not_hide_in_other_characters() -> None:
    """Review B3: an en dash, a full-width minus, full-width digits and letters."""

    a = Allowed()
    a.integers.add(2)  # a balance of +2
    a.scores.add(100)
    a.mates.add(4)
    problems = lambda text: check_sentences(
        "ko", [{"text": text, "class": "sourced", "cites": ["p"]}], {"p": a}
    )
    assert problems("균형은 2점이다.") == []
    assert problems("균형은 –2점이다.") and problems("평가는 –1.00이다.")
    assert problems("평가는 －1.00이다.") and problems("백은 Ｍ３로 이긴다.")
    assert problems("백은 ３수 만에 이긴다.")
    assert problems("백은 ٣수 만에 이긴다.")[0]["problem"] == "digits other than 0-9"


def test_a_move_number_holds_across_any_whitespace() -> None:
    """Re-review B3: `17.  Rxe3` (17...Rxe3 is black's) split into `17` and `Rxe3`, both cited."""

    problems = lambda text: check_sentences(
        "ko", [{"text": text, "class": "sourced", "cites": ["p"]}], {"p": _allowed()}
    )
    for text in ("17.  Rxe3", "17.\tRxe3", "17.\nRxe3", "17 . Rxe3", "17\u00a0.\u3000Rxe3",
                 "17.. Rxe3", "17 .. Rxe3"):  # fmt: skip
        assert problems(f"{text}로 교환한다."), text
        assert tokens(text)[0].startswith("17"), text
    for text in ("17... Rxe3", "17...  Rxe3", "17 ... Rxe3", "17...\nRxe3", "17.\tNe3"):
        assert problems(f"{text}로 교환한다.") == [], text


def test_a_sign_a_number_and_a_move_number_hold_across_any_gap() -> None:
    """Re-review B4: a sign apart from its number, an invisible character between a move number
    and its move; AM4 also a mate mark apart, a homoglyph and a combining mark on a token."""

    a = Allowed()
    a.integers |= {2, 3}  # a balance of +2, a count of 3
    a.scores.add(100)  # +1.00
    a.add_line("rn2r3/p2p1k1p/b7/1pp5/8/2P1N3/P2N1PPP/R1B1KB1R b KQ - 4 17", ["e8e3"])  # 17...Rxe3
    problems = lambda text: check_sentences(
        "ko", [{"text": text, "class": "sourced", "cites": ["p"]}], {"p": a}
    )
    for text in ("평가는 - 1.00이다.", "백은 − 2점을 얻었다.", "평가는 -(1.00)이다.",
                 "평가는 -약 1.00이다.", "17.\u200bRxe3로 교환한다.", "17.\u3164Rxe3로 교환한다.",
                 "17.\uffa0Rxe3로 교환한다.", "17.\u2800Rxe3로 교환한다.", "백은 M 3로 이긴다.",
                 "백은 # 3로 이긴다.", "Rx\u04353로 교환한다.", "평가는 1\u0301.00이다.",
                 "백은 2점을 얻었다 - 3수 동안."):  # a dash before a number is its sign  # fmt: skip
        assert problems(text), text
    for text in ("평가는 - 약 1.00이다.", "평가는 - (+1.00)이다.", "백은 M 약 3로 이긴다.",
                 "백은 2점을 얻었다 - 그 뒤 3수 동안.", "Rxe3 — 백은 2점을 얻는다.",
                 "Rxe3 - 17...Rxe3로 교환한다."):  # B5; a dash before a digit is a sign  # fmt: skip
        assert problems(text), text
    for text in ("평가는 + 1.00이다.", "백은 2점을 얻는다 — 좋은 수다.", "Rxe3 — 좋은 수다.",
                 "17...\u200bRxe3로 교환한다.",
                 "Rxe3로 교환한다 -", "M과 #은 메이트를 뜻한다."):  # fmt: skip
        assert problems(text) == [], text


def test_a_signed_integer_needs_its_sign() -> None:
    a = Allowed()
    a.integers.add(3)  # a balance of +3
    assert check_token("-3", a) is not None and check_token("3", a) is None
    assert check_token("+3", a) is None


def test_s1_and_s2() -> None:
    allowed = {"p1": _allowed()}
    ok = [{"text": "17.Ne3는 최선이다.", "class": "sourced", "cites": ["p1"]}]
    assert check_sentences("ko", ok, allowed) == []
    rules = lambda problems: [p["rule"] for p in problems]
    assert rules(check_sentences("en", ok, allowed)) == ["S1"]
    assert rules(check_sentences("ko", [], allowed)) == ["S1"]
    assert rules(check_sentences("ko", ok * 13, allowed)) == ["S1"]
    assert "S1" in rules(check_sentences("ko", [ok[0] | {"text": "가" * 301}], allowed))
    assert rules(check_sentences("ko", [ok[0] | {"class": "interpretation"}], allowed)) == ["S1"]
    assert rules(check_sentences("ko", [ok[0] | {"cites": []}], allowed)) == ["S2"]
    assert rules(check_sentences("ko", [ok[0] | {"cites": ["p9"]}], allowed)) == ["S2"]
    assert rules(check_sentences("ko", [ok[0] | {"cites": [{"id": "p1"}]}], allowed)) == ["S2"]
    # rev. 24: a sourced sentence may say it is a fact or an inference; nothing else
    assert check_sentences("ko", [ok[0] | {"kind": "inference"}], allowed) == []
    assert rules(check_sentences("ko", [ok[0] | {"kind": "guess"}], allowed)) == ["S1"]
    interpretation = {
        "text": "18.Ne3였다면 좋았을 것이다.",
        "class": "interpretation",
        "cites": ["p1"],
    }
    assert rules(check_sentences("ko", [*ok, interpretation], allowed)) == ["S3"]  # S4


# -- submit_commentary ----------------------------------------------------------------------------


@pytest.fixture
def s(tmp_path):
    s = session(tmp_path)
    s.open_game(pgn=GAME)
    yield s
    s.close()


def _submission(s) -> dict:
    record = s.ply(G1, 3, view="full")
    j = record["analysis"]["judgements"][0]
    claim = next(c for c in record["analysis"]["claims"] if c["status"] == "supported")
    x = s.explore(G1, {"ply": 4, "at": "after"}, ["Nc3", "Nxd5", "Nxd5", "Qxd5"])
    cp = j["best"]["score"]["cp"]
    propositions = [
        {"id": "p1", "kind": "judgement", "judgement": j["ref"], "move": "exd5",
         "grade": j["grade"], "label": j["label"], "best_move": j["best"]["move"]["san"]},
        {"id": "p2", "kind": "engine_score", "line": j["best"]["ref"],
         "move": j["best"]["move"]["uci"], "score": j["best"]["score"]},
        {"id": "p3", "kind": "material", "line": x["ref"], "from": 0, "to": 3, "side": "white",
         "balance": 2},
        {"id": "p4", "kind": "claim", "claim": claim["ref"], "use": "line_fact",
         "scopes": claim["effective_scopes"]},
    ]  # fmt: skip
    sentences = [
        {"text": f"2.exd5는 {j['grade']}이다.", "class": "sourced", "cites": ["p1"]},
        {"text": f"엔진은 {j['best']['move']['san']}에 {cp / 100:+.2f}을 준다.", "class": "sourced",
         "cites": ["p2"]},
        {"text": "3.Nc3 Nxd5 4.Nxd5에서 백은 2점을 얻는다.", "class": "sourced", "cites": ["p3"]},
        {"text": "중앙을 서두른 수로 보인다.", "class": "interpretation", "cites": ["p4"]},
    ]  # fmt: skip
    return {"propositions": propositions, "sentences": sentences}


def test_an_accepted_commentary_is_stored_with_its_sources(s, tmp_path) -> None:
    submission = _submission(s)
    answer = s.submit_commentary(G1, ply=3, agent={"name": "t", "model": "m"}, **submission)
    assert answer["accepted"] and answer["level"] == "SOURCE_VERIFIED", answer
    [stored] = s.commentary(G1, 3)["commentaries"]
    assert stored["id"] == answer["id"] and stored["stale"] is False
    assert stored["subject"] == {"path": ["e2e4", "d7d5", "e4d5"], "ply": 3, "played": True}
    assert stored["bundle"]["tree"] == s.ply(G1, 3, view="full")["bundle"]["tree"]
    judgement = stored["propositions"][0]
    assert judgement["sources"][0]["source"]["path"] == ["e2e4", "d7d5", "e4d5"]
    assert "item" not in judgement["sources"][0]  # the source, not the served answer
    assert [x["by_agent"] for x in stored["sentences"]] == [False, False, True, False]
    assert stored["sentences"][3]["class"] == "interpretation"
    assert stored["agent_build"]["tools"] == "agent_tools_v11"
    files = list((tmp_path / "commentary").rglob("*.json"))
    assert len(files) == 1 and not list((tmp_path / "commentary").rglob("*.tmp"))


def test_a_sentence_kind_is_kept_on_sourced_sentences_only(s) -> None:
    """Rev. 24: `kind` (fact or inference) is stored on a sourced sentence; an interpretation's is
    dropped (an interpretation is the commentator's judgement, neither)."""

    submission = _submission(s)
    for sentence, kind in zip(submission["sentences"], ("fact", "fact", "inference", "inference"), strict=True):
        sentence["kind"] = kind
    answer = s.submit_commentary(G1, ply=3, agent={"name": "t"}, **submission)
    assert answer["accepted"], answer
    [stored] = s.commentary(G1, 3)["commentaries"]
    assert [x.get("kind") for x in stored["sentences"]] == ["fact", "fact", "inference", None]


def test_a_refused_commentary_names_every_violation_and_stores_nothing(s, tmp_path) -> None:
    submission = _submission(s)
    submission["propositions"][0]["grade"] = "blunder"  # not Calliope's grade
    submission["sentences"][1]["text"] = "엔진은 +7.77을 준다."
    answer = s.submit_commentary(G1, ply=3, agent={"name": "t"}, **submission)
    assert not answer["accepted"]
    found = {(v.get("proposition"), v.get("rule"), v.get("field")) for v in answer["violations"]}
    assert ("p1", None, "grade") in found and (None, "subject", None) in found
    assert any(v.get("token") == "+7.77" for v in answer["violations"])
    assert any(v.get("problem_en", "").startswith("no verified proposition") for v in
               answer["violations"])  # the sentence citing p1 (Korean `problem`, AG8-D §7)  # fmt: skip
    assert not (tmp_path / "commentary").exists()


def test_the_subject_needs_its_own_judgement(s) -> None:
    submission = _submission(s)
    other = s.ply(G1, 2, view="full")["analysis"]["judgements"][0]
    submission["propositions"][0] = {"id": "p1", "kind": "judgement", "judgement": other["ref"],
                                     "move": other["move"]["uci"], "grade": other["grade"],
                                     "label": other["label"],
                                     "best_move": other["best"]["move"]["uci"]}  # fmt: skip
    submission["sentences"][0]["text"] = "이 수는 판정을 받았다."
    answer = s.submit_commentary(G1, ply=3, agent={"name": "t"}, **submission)
    assert [v["rule"] for v in answer["violations"]] == ["subject"]


def test_a_sentence_with_no_token_citing_an_unrelated_claim_is_only_source_verified(s) -> None:
    """The review's B1 case: accepted, as SOURCE_VERIFIED only — the wording is not verified."""

    submission = _submission(s)
    submission["sentences"] = [submission["sentences"][0],
                               {"text": "이 수는 상대의 퀸을 잡는다.", "class": "sourced",
                                "cites": ["p4"]}]  # fmt: skip
    answer = s.submit_commentary(G1, ply=3, agent={"name": "t"}, **submission)
    assert answer["accepted"] and answer["level"] == "SOURCE_VERIFIED"
    stored = s.commentary(G1, 3)["commentaries"][0]
    assert stored["check"] == "commentary_check_v6" and stored["level"] == "SOURCE_VERIFIED"


def test_a_judged_move_is_a_subject(s) -> None:
    judged = s.judge_move(G1, {"ply": 3, "at": "before"}, "Nc3", view="full")
    j = judged["analysis"]["judgements"][0]
    p = {"id": "p1", "kind": "judgement", "judgement": j["ref"], "move": "Nc3",
         "grade": j["grade"], "label": j["label"], "best_move": j["best"]["move"]["uci"]}  # fmt: skip
    sentence = {"text": "2.Nc3도 둘 만했다.", "class": "sourced", "cites": ["p1"]}
    answer = s.submit_commentary(G1, position={"ply": 3, "at": "before"}, move="Nc3",
                                 agent={"name": "t"}, propositions=[p], sentences=[sentence])  # fmt: skip
    assert answer["accepted"], answer
    stored = s.commentary(G1, position={"ply": 3, "at": "before"}, move="Nc3")
    assert stored["commentaries"][0]["subject"]["played"] is False


def test_a_commentary_stays_current_when_only_the_tree_files_bytes_change(s, tmp_path) -> None:
    """PF-D §12 (PF1 review N1): the list judges by the graph, as `show_game` and the viewer do."""

    answer = s.submit_commentary(G1, ply=3, agent={"name": "t", "model": "m"}, **_submission(s))
    [path] = list((tmp_path / "commentary").rglob("*.json"))
    record = json.loads(path.read_bytes())
    path.write_text(json.dumps(record | {"bundle": record["bundle"] | {"tree": "0" * 64}}))
    [listed] = s.commentary(G1, 3)["commentaries"]
    assert listed["id"] == answer["id"] and listed["stale"] is False
    path.write_text(json.dumps(record | {"bundle": record["bundle"] | {"graph": "0" * 64}}))
    assert s.commentary(G1, 3)["commentaries"][0]["stale"] is True
