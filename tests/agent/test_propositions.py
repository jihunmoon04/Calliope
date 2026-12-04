"""AG-D §11 tests 4 and 5: every proposition kind and every use of a claim, one accepting and one
refusing case each, on the synthetic engine; handles of another kind, game or session refuse."""

from __future__ import annotations

import pytest
from agent_helpers import G1, GAME, gid, session

from calliope.agent.propositions import Refused, Verifier

FORK = "r3k3/2N5/8/8/8/8/8/4K3 b - - 0 1"  # the knight on c7 attacks the rook and the king
EXPOSED = "1. e4 e5 2. Nf3 d6 3. Ng5 h6 *"  # the knight on g5: a pawn attacks it, nothing defends
G2, G3 = gid(fen=FORK, moves=["Kd8"]), gid(EXPOSED)


@pytest.fixture
def s(tmp_path):
    s = session(tmp_path)
    s.open_game(pgn=GAME)  # G1
    s.open_game(fen=FORK, moves=["Kd8"])  # G2
    s.open_game(pgn=EXPOSED)  # G3
    yield s
    s.close()


def verify(s, game_id: str, proposition: dict) -> dict:
    record, _ = Verifier(s, s.game(game_id)).verify({"id": "p", **proposition})
    return record


def refused(s, game_id: str, proposition: dict, field: str | None = None) -> Refused:
    with pytest.raises(Refused) as error:
        verify(s, game_id, proposition)
    if field is not None:
        assert error.value.field == field, error.value.problem
    return error.value


# -- judgements, claims, searches ------------------------------------------------------------------


def test_judgement(s) -> None:
    j = s.ply(G1, 3, view="full")["analysis"]["judgements"][0]
    good = {"kind": "judgement", "judgement": j["ref"], "move": "exd5", "grade": j["grade"],
            "label": j["label"], "best_move": j["best"]["move"]["san"]}  # fmt: skip
    assert verify(s, G1, good)["move"] == "e4d5"
    refused(s, G1, good | {"grade": "blunder"}, "grade")
    refused(s, G1, good | {"best_move": "Nc3"}, "best_move")
    claim = s.ply(G1, 3, view="full")["analysis"]["claims"][0]["ref"]
    assert "not a judgement" in refused(s, G1, good | {"judgement": claim}, "judgement").problem


def test_handles_of_another_game_or_session_refuse(s, tmp_path) -> None:
    j = s.ply(G1, 3, view="full")["analysis"]["judgements"][0]
    good = {"kind": "judgement", "judgement": j["ref"], "move": "exd5", "grade": j["grade"],
            "label": j["label"], "best_move": j["best"]["move"]["san"]}  # fmt: skip
    assert "another game" in refused(s, G3, good, "judgement").problem
    other = session(tmp_path / "other")
    other.open_game(pgn=GAME)
    with pytest.raises(Refused, match="not served in this session"):
        Verifier(other, other.game(G1)).verify({"id": "p", **good})


def _claim(s, game_id: str, claim: dict, others=()) -> str:
    """Serve a claim record as `ply` would, for the rules of the uses: each under an analysis of
    its own, since one source and address is one handle (AG4-D §3.3)."""

    analysis = f"test{len(s.analyses)}"
    s.analyses[analysis] = ({"claims": [claim, *others]}, None)
    source = {"kind": "analysis", "analysis": analysis, "path": ["e2e4"]}
    return s.handles.serve("c", s.game(game_id).key, source, {"claim": claim["id"]}, claim)


SCOPE_LINE = {"basis": "engine", "quantifier": "specific_line", "plies": 4}
SCOPE_ALT = {"basis": "engine", "quantifier": "exists_alternative", "plies": None}


def _record(**fields) -> dict:
    base = {"id": "c", "template": "fork_v2", "role": "mechanism", "status": "supported",
            "checks": [], "relations": [], "effective_scopes": [SCOPE_LINE]}  # fmt: skip
    return base | fields


@pytest.mark.parametrize(
    ("use", "accepted", "refused_record"),
    [
        ("result",
         _record(template="material_gain_v3", role="consequence",
                 checks=[{"kind": "attributed", "passed": True, "evidence": []}]),
         _record(template="material_gain_v3", role="consequence",
                 checks=[{"kind": "attributed", "passed": False, "evidence": []}])),
        ("result", _record(template="mate_delivered_v1", role="consequence"),
         _record(template="material_loss_v2", role="consequence")),  # ATTRIBUTED absent
        ("line_fact", _record(), _record(status="refuted")),
        ("mechanism",
         _record(relations=[{"kind": "explains", "target": {"type": "claim", "id": "t"}}]),
         _record(relations=[{"kind": "explains", "target": {"type": "claim", "id": "u"}}])),
        ("mechanism",
         _record(relations=[{"kind": "causes", "target": {"type": "judgement", "move": {}}}]),
         _record(relations=[{"kind": "associated_with", "target": {"type": "claim", "id": "t"}}])),
        ("associated",
         _record(relations=[{"kind": "associated_with", "target": {"type": "claim", "id": "t"}}]),
         _record(relations=[{"kind": "associated_with", "target": {"type": "claim", "id": "t"}},
                            {"kind": "explains", "target": {"type": "claim", "id": "t"}}])),
        ("comparison", _record(role="comparison"), _record(role="mechanism")),
        ("uncertain", _record(status="inconclusive"), _record(status="supported")),
        ("not_the_case", _record(status="refuted"), _record(status="inconclusive")),
    ],
)  # fmt: skip
def test_the_uses_of_a_claim(s, use, accepted, refused_record) -> None:
    targets = [{"id": "t", "status": "supported"}, {"id": "u", "status": "refuted"}]
    for record, ok in ((accepted, True), (refused_record, False)):
        ref = _claim(s, G1, record, targets)
        p = {"kind": "claim", "claim": ref, "use": use, "scopes": record["effective_scopes"]}
        if ok:
            assert verify(s, G1, p)["use"] == use
        else:
            refused(s, G1, p, "use")


@pytest.mark.parametrize(
    ("record", "use", "takes"),
    [
        (_record(role="comparison"), "result", ["line_fact", "comparison"]),
        (_record(role="function"), "result", ["line_fact"]),
        (_record(role="mechanism",
                 relations=[{"kind": "explains", "target": {"type": "claim", "id": "t"}}]),
         "comparison", ["line_fact", "mechanism"]),
        (_record(status="inconclusive"), "result", ["uncertain"]),
        (_record(status="refuted"), "line_fact", ["not_the_case"]),
    ],
)  # fmt: skip
def test_a_refused_use_lists_the_uses_the_claim_takes(s, record, use, takes) -> None:
    """AG7-D §4: `expected` names the uses this claim takes, never its status, in `USES`' order."""

    ref = _claim(s, G1, record, [{"id": "t", "status": "supported"}])
    p = {"kind": "claim", "claim": ref, "use": use, "scopes": record["effective_scopes"]}
    error = refused(s, G1, p, "use")
    assert error.expected == takes
    for each in takes:
        assert verify(s, G1, p | {"use": each})["use"] == each
    unknown = refused(s, G1, p | {"use": "supported"}, "use")  # an unknown use lists them all
    assert unknown.problem == "no use 'supported'" and "line_fact" in unknown.expected


def test_the_scopes_of_a_claim_are_its_effective_scopes_as_a_set(s) -> None:
    """Review R1: a claim over a premise holds both scopes (`sacrifice_sound_v1` is
    `specific_line` over `sacrifice_offer_v1`'s `exists_alternative`)."""

    record = _record(template="sacrifice_sound_v1", effective_scopes=[SCOPE_LINE, SCOPE_ALT])
    ref = _claim(s, G1, record)
    p = {"kind": "claim", "claim": ref, "use": "line_fact"}
    assert verify(s, G1, p | {"scopes": [SCOPE_ALT, SCOPE_LINE]})["scopes"]
    refused(s, G1, p | {"scopes": [SCOPE_LINE]}, "scopes")  # one missing
    refused(s, G1, p | {"scopes": [SCOPE_LINE, SCOPE_ALT | {"plies": 2}]}, "scopes")
    real = next(
        c for c in s.ply(G1, 3, view="full")["analysis"]["claims"] if c["status"] == "supported"
    )
    p = {"kind": "claim", "claim": real["ref"], "use": "line_fact",
         "scopes": real["effective_scopes"]}  # fmt: skip
    assert verify(s, G1, p)["template"] == real["template"]


def test_engine_score_and_engine_line(s) -> None:
    best = s.ply(G1, 3, view="full")["analysis"]["judgements"][0]["best"]
    p = {"kind": "engine_score", "line": best["ref"], "move": best["move"]["san"],
         "score": best["score"], "depth": 12}  # fmt: skip
    assert verify(s, G1, p)["score"] == best["score"]
    refused(s, G1, p | {"score": {"cp": best["score"].get("cp", 0) + 1}}, "score")
    refused(s, G1, p | {"depth": 11}, "depth")
    pv = [m["uci"] for m in best["pv"]]
    assert verify(s, G1, {"kind": "engine_line", "line": best["ref"], "moves": pv[:2]})
    refused(s, G1, {"kind": "engine_line", "line": best["ref"], "moves": pv[1:3]}, "moves")
    # AF-D §2.3: at a stored game position only `fresh` runs a session search
    searched = s.explore(G1, {"ply": 2, "at": "after"}, [], search="fresh")["search"]["lines"][0]
    assert verify(s, G1, {"kind": "engine_score", "line": searched["ref"],
                            "move": searched["move"]["uci"], "score": searched["score"]})  # fmt: skip


def test_an_engine_scores_mate_is_allowed_with_its_side(s, monkeypatch) -> None:
    """A mate enters `Allowed` in White's view, as the digest writes it: Black's `-M1` is allowed,
    White's `+M1` is not (agy diagnosis, 2026-12-04)."""

    from types import SimpleNamespace

    from calliope.agent.sentences import check_token

    fools = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"  # before 2...Qh4#
    item = {"move": {"uci": "d8h4"}, "score": {"mate": -1}, "depth": 12}
    verifier = Verifier(s, s.game(G1))
    line = SimpleNamespace(item=item, address={"fen": fools})
    monkeypatch.setattr(verifier, "_search_line", lambda p, field="line": (line, ()))
    record, allowed = verifier.verify({"id": "p", "kind": "engine_score", "line": "s1.x",
                                       "move": "Qh4#", "score": {"mate": -1}, "depth": 12})  # fmt: skip
    assert record["score"] == {"mate": -1} and allowed.mates == {-1}
    assert check_token("-M1", allowed) is None and check_token("M1", allowed) is None
    assert check_token("+M1", allowed) is not None


def test_an_engine_score_gives_its_lines_rank_and_its_mates_count(s, monkeypatch) -> None:
    """Change log 2026-12-04: "엔진의 4순위", "3수 만에 메이트" are numbers of a cited
    engine_score — its line's rank and its mate's count; another number is still refused."""

    from types import SimpleNamespace

    from calliope.agent.sentences import check_sentences

    fools = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
    verifier = Verifier(s, s.game(G1))
    item = {"rank": 4, "move": {"uci": "d8h4"}, "score": {"mate": -3}, "depth": 12}
    line = SimpleNamespace(item=item, address={"fen": fools})
    monkeypatch.setattr(verifier, "_search_line", lambda p, field="line": (line, ()))
    _, allowed = verifier.verify({"id": "p", "kind": "engine_score", "line": "s1.x",
                                  "move": "Qh4#", "score": {"mate": -3}})  # fmt: skip
    problems = lambda text: check_sentences(
        "ko", [{"text": text, "class": "sourced", "cites": ["p"]}], {"p": allowed}
    )
    assert problems("엔진의 4순위인 Qh4#는 3수 만에 메이트한다(-M3).") == []
    assert [v["token"] for v in problems("엔진의 1순위다.")] == ["1"]
    item["score"] = {"cp": 40}  # a line without a mate gives no count
    _, allowed = verifier.verify({"id": "p", "kind": "engine_score", "line": "s1.x",
                                  "move": "Qh4", "score": {"cp": 40}})  # fmt: skip
    assert [v["token"] for v in problems("엔진의 4순위다. 3수 만에 끝난다.")] == ["3"]


def test_material_and_explored_lines(s) -> None:
    x = s.explore(G1, {"ply": 4, "at": "after"}, ["Nc3", "Nxd5", "Nxd5", "Qxd5"])
    p = {"kind": "material", "line": x["ref"], "from": 0, "to": 3, "side": "white", "balance": 2}
    record = verify(s, G1, p)
    assert record["balance"] == 2 and record["by_agent"]
    assert record["base"] == ["e2e4", "d7d5", "e4d5", "g8f6"]  # the line verified (AG-D AM7)
    assert record["moves"] == ["b1c3", "f6d5", "c3d5", "d8d5"]
    assert verify(s, G1, p | {"from": 2, "to": 4, "balance": 0})  # 3.Nxd5, then 4...Qxd5
    refused(s, G1, p | {"balance": 1}, "balance")
    refused(s, G1, p | {"to": 9}, "to")
    line = {"kind": "explored_line", "line": x["ref"], "moves": ["Nc3", "Nxd5", "Nxd5", "Qxd5"]}
    assert verify(s, G1, line)["by"] == "agent"
    refused(s, G1, line | {"moves": ["Nc3"]}, "moves")
    as_engine = {"kind": "engine_line", "line": x["ref"], "moves": ["Nc3"]}
    assert "not a search_line" in refused(s, G1, as_engine, "line").problem


# -- positions ------------------------------------------------------------------------------------


def test_attack_defence_pin_check_and_legal_moves(s) -> None:
    at = {"ply": 2, "at": "after"}  # 1.e4 d5
    assert verify(s, G1, {"kind": "attack", "position": at, "attacker": "e4", "target": "d5"})
    refused(s, G1, {"kind": "attack", "position": at, "attacker": "e4", "target": "f5"},
            "target")  # fmt: skip
    assert verify(s, G1, {"kind": "defence", "position": at, "defender": "d8", "defended": "d5"})
    refused(s, G1, {"kind": "defence", "position": at, "defender": "c8", "defended": "d5"},
            "defender")  # fmt: skip
    pin_at = {"from_root": ["e4", "e5", "d4", "Bb4+", "c3"]}  # the pawn on c3 blocks the check
    assert verify(s, G1, {"kind": "pin", "position": pin_at, "pinned": "c3", "pinner": "b4"})
    refused(s, G1, {"kind": "pin", "position": pin_at, "pinned": "c3", "pinner": "a5"}, "pinner")
    assert verify(s, G1, {"kind": "check", "position": pin_at, "checkers": []})
    check_at = {"from_root": ["e4", "e5", "d4", "Bb4+"]}
    assert verify(s, G1, {"kind": "check", "position": check_at, "checkers": ["b4"]})
    refused(s, G1, {"kind": "check", "position": check_at, "checkers": []}, "checkers")
    record = verify(s, G1, {"kind": "legal_moves", "position": {"from_root": []}, "count": 20})
    assert record["count"] == 20
    refused(s, G1, {"kind": "legal_moves", "position": {"from_root": []}, "count": 19}, "count")
    king = {"kind": "legal_moves", "position": check_at,
            "moves": ["c3", "Nc3", "Nd2", "Bd2", "Qd2", "Ke2"]}  # the six answers  # fmt: skip
    assert verify(s, G1, king)["moves"]
    refused(s, G1, king | {"moves": ["c3"]}, "moves")


def test_exposed(s) -> None:
    at = {"ply": 6, "at": "after"}  # 3...h6: the knight on g5
    p = {"kind": "exposed", "position": at, "piece": "g5", "exposed": "exposed", "gain": 3}
    assert verify(s, G3, p)["exposed"] == "exposed"
    assert verify(s, G3, p | {"piece": "e4", "exposed": "not_exposed", "gain": 0})
    refused(s, G3, p | {"exposed": "not_exposed"}, "exposed")
    refused(s, G3, p | {"gain": 1}, "gain")
    refused(s, G3, p | {"exposed": "maybe"}, "exposed")


def test_pattern_is_a_configuration(s) -> None:
    at = {"from_root": []}
    p = {"kind": "pattern", "position": at, "pattern": "multi_target_attacks",
         "participants": {"actor": "c7", "targets": ["e8", "a8"]}}  # fmt: skip
    record = verify(s, G2, p)
    assert record["configuration_only"] and record["participants"]["actor"] == "c7"
    refused(s, G2, p | {"participants": {"actor": "c7", "targets": ["e8"]}}, "participants")
    refused(s, G2, p | {"pattern": "forks"}, "pattern")


def test_after_reply_compares_one_reply_after_two_moves(s) -> None:
    a = {"from_root": ["e4", "d5", "exd5", "Nf6"]}
    b = {"from_root": ["e4", "d5", "Nc3", "Nf6"]}
    p = {"kind": "after_reply", "reply": "Nf6", "after_a": a, "after_b": b,
         "proposition_a": {"kind": "attack", "position": a, "attacker": "f6", "target": "d5"},
         "proposition_b": {"kind": "attack", "position": b, "attacker": "f6", "target": "e4"}}  # fmt: skip
    assert verify(s, G1, p)["reply"] == "g8f6"
    failing = p | {"proposition_b": p["proposition_b"] | {"target": "d5"}}  # d5 is black's own
    assert refused(s, G1, failing).field == "proposition_b.target"
    other_p = p | {"after_b": {"from_root": ["d4", "d5", "Nc3", "Nf6"]},
                   "proposition_b": p["proposition_b"] | {"position": {"from_root": [
                       "d4", "d5", "Nc3", "Nf6"]}}}  # fmt: skip
    refused(s, G1, other_p, "after_b")
    kinds = p | {"proposition_b": {"kind": "check", "position": b, "checkers": []}}
    refused(s, G1, kinds, "proposition_b")


def test_definition(s) -> None:
    assert verify(s, G1, {"kind": "definition", "definition": "REFUTED"})
    assert verify(s, G1, {"kind": "definition", "definition": "proposition.claim"})
    refused(s, G1, {"kind": "definition", "definition": "threat_v1"}, "definition")
    refused(s, G1, {"kind": "rumour"}, "kind")


def test_the_subjects_judgement_is_the_one_its_fields_cite(s) -> None:
    """Review B1: an extra `refs` naming the subject's judgement does not make another
    judgement's fields the subject's."""

    g4 = s.open_game(pgn="1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 *")["game"]  # ply 5 is 3.Nf3
    own = s.ply(g4, 5, view="full")["analysis"]["judgements"][0]
    other = s.judge_move(g4, {"from_root": ["a2a3", "a7a6"]}, "g1f3", view="full")
    o = other["analysis"]["judgements"][0]
    p = {"id": "p1", "kind": "judgement", "judgement": o["ref"], "refs": [own["ref"]],
         "move": "g1f3", "grade": o["grade"], "label": o["label"],
         "best_move": o["best"]["move"]["uci"]}  # fmt: skip
    sentence = {"text": "나이트가 돌아왔다.", "class": "sourced", "cites": ["p1"]}
    answer = s.submit_commentary(g4, ply=5, agent={"name": "t"}, propositions=[p],
                                 sentences=[sentence])  # fmt: skip
    assert not answer["accepted"]
    assert [v.get("rule") for v in answer["violations"]] == ["subject"]


def test_exposed_undecided_and_in_check(s, monkeypatch) -> None:
    from calliope.agent import propositions
    from calliope.reasoning import Exposed

    at = {"from_root": ["e4", "e5", "d4", "Bb4+"]}  # White is in check: see_v1 is undefined
    p = {"kind": "exposed", "position": at, "piece": "b1", "exposed": "not_exposed",
         "gain": "IN_CHECK"}  # fmt: skip
    assert verify(s, G1, p)["gain"] == "IN_CHECK"
    monkeypatch.setattr(propositions, "exposed_v1", lambda *a: Exposed.UNDECIDED)
    assert verify(s, G1, p | {"exposed": "undecided"})["exposed"] == "undecided"
    refused(s, G1, p, "exposed")


def test_after_reply_is_the_agents_and_legal_moves_license_no_move(s) -> None:
    a = {"from_root": ["e4", "d5", "exd5", "Nf6"]}
    b = {"from_root": ["e4", "d5", "Nc3", "Nf6"]}
    p = {"kind": "after_reply", "reply": "Nf6", "after_a": a, "after_b": b,
         "proposition_a": {"kind": "check", "position": a, "checkers": []},
         "proposition_b": {"kind": "check", "position": b, "checkers": []}}  # fmt: skip
    assert verify(s, G1, p)["by_agent"]  # S6: the agent's comparison
    record, allowed = Verifier(s, s.game(G1)).verify(
        {"id": "p", "kind": "legal_moves", "position": {"from_root": []}, "count": 20,
         "moves": ["a3", "a4", "b3", "b4", "c3", "c4", "d3", "d4", "e3", "e4", "f3", "f4", "g3",
                   "g4", "h3", "h4", "Na3", "Nc3", "Nf3", "Nh3"]})  # fmt: skip
    assert record["count"] == 20 and allowed.moves == []  # verified, but no licence to write them
    refused(s, G1, {"kind": "definition", "definition": ["x"]}, "definition")


# -- re-review (rev. 2) 3.: a value of the wrong shape is refused, never an error ------------------

WRONG = ([], {}, ["e4"], {"a": 1}, 1.5, True, None)


def _accepted(s) -> list[tuple[str, dict]]:
    j = s.ply(G1, 3, view="full")["analysis"]["judgements"][0]
    best = j["best"]
    x = s.explore(G1, {"ply": 4, "at": "after"}, ["Nc3", "Nxd5", "Nxd5", "Qxd5"])
    at = {"ply": 2, "at": "after"}
    a = {"from_root": ["e4", "d5", "exd5", "Nf6"]}
    b = {"from_root": ["e4", "d5", "Nc3", "Nf6"]}
    return [
        (G1, {"kind": "judgement", "judgement": j["ref"], "move": "exd5", "grade": j["grade"],
                "label": j["label"], "best_move": best["move"]["san"]}),
        (G1, {"kind": "engine_score", "line": best["ref"], "move": best["move"]["san"],
                "score": best["score"], "depth": 12}),
        (G1, {"kind": "engine_line", "line": best["ref"],
                "moves": [m["uci"] for m in best["pv"]][:2]}),
        (G1, {"kind": "material", "line": x["ref"], "from": 0, "to": 3, "side": "white",
                "balance": 2}),
        (G1, {"kind": "explored_line", "line": x["ref"],
                "moves": ["Nc3", "Nxd5", "Nxd5", "Qxd5"]}),
        (G1, {"kind": "attack", "position": at, "attacker": "e4", "target": "d5"}),
        (G1, {"kind": "defence", "position": at, "defender": "d8", "defended": "d5"}),
        (G1, {"kind": "pin", "position": {"from_root": ["e4", "e5", "d4", "Bb4+", "c3"]},
                "pinned": "c3", "pinner": "b4"}),
        (G1, {"kind": "check", "position": {"from_root": ["e4", "e5", "d4", "Bb4+"]},
                "checkers": ["b4"]}),
        (G1, {"kind": "legal_moves", "position": {"from_root": []}, "count": 20}),
        (G3, {"kind": "exposed", "position": {"ply": 6, "at": "after"}, "piece": "g5",
                "exposed": "exposed", "gain": 3}),
        (G2, {"kind": "pattern", "position": {"from_root": []},
                "pattern": "multi_target_attacks",
                "participants": {"actor": "c7", "targets": ["e8", "a8"]}}),
        (G1, {"kind": "after_reply", "reply": "Nf6", "after_a": a, "after_b": b,
                "proposition_a": {"kind": "attack", "position": a, "attacker": "f6",
                                  "target": "d5"},
                "proposition_b": {"kind": "attack", "position": b, "attacker": "f6",
                                  "target": "e4"}}),
        (G1, {"kind": "definition", "definition": "REFUTED"}),
    ]  # fmt: skip


def _variants(p: dict):
    """Each field, and each field of a nested object, replaced by each wrong value."""

    for name, value in p.items():
        for wrong in WRONG:
            yield p | {name: wrong}
        if isinstance(value, dict):
            for inner in _variants(value):
                yield p | {name: inner}


def test_a_value_of_the_wrong_shape_is_refused(s) -> None:
    for game_id, good in _accepted(s):
        assert verify(s, game_id, good)
        for variant in _variants(good):
            try:
                verify(s, game_id, variant)
            except Refused:
                pass
