"""Harness rev. 20: atomic `b`/`m` handle codes, lightweight submission, and `harness_frames_v7`."""

from __future__ import annotations

import json
from types import SimpleNamespace

import anyio
from agent_helpers import GAME, session

from calliope.agent.record import HANDLE, identity_fields
from tools.rx import frames, harness
from tools.rx import model as rx_model
from tools.rx import run as rx_run


def _hex24(tag: str) -> str:
    return (tag * 24)[:24]


def test_material_handle_identity_explore_and_compare_lines(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CALLIOPE_STANDING_NUMBERS", "1")
    s = session(tmp_path)
    try:
        game = s.open_game(pgn=GAME, plies="1-3")["game"]
        d3 = s.ply(game, 3)

        ex = s.explore(game, {"ply": 2, "at": "after"}, ["Nf3", "Nc6"])
        m_ref = ex["ledger"]["ref"]
        assert isinstance(m_ref, str) and m_ref.startswith("m") and HANDLE.fullmatch(m_ref)

        det = s.detail(game, m_ref)
        assert det["kind"] == "material"
        assert det["item"]["line"] == ex["ref"]
        assert det["item"]["balance"] == ex["ledger"]["net"][ex["ledger"]["plies"][0]["side"]]

        addr = {
            "from": ["e2e4", "d7d5"],
            "moves": ["g1f3", "b8c6"],
            "by": "agent",
            "start": 0,
            "end": 2,
            "side": "white",
            "origins": ["agent", "agent"],
        }
        assert identity_fields("material", "g", {"kind": "facts_tree"}, addr) == identity_fields(
            "material", "g", {"kind": "facts_tree"}, dict(addr)
        )
        assert identity_fields("material", "g", {}, addr) != identity_fields(
            "material", "g", {}, addr | {"origins": ["agent", "search"]}
        )
        # Same moves with different ply origins get distinct `m` handles.
        g_obj = s.game(game)
        m_search = s._serve_material(
            g_obj,
            ex["ref"],
            tuple(ex["start"]["from_root"]),
            ex["end"]["from_root"][len(ex["start"]["from_root"]) :],
            "agent",
            {
                **ex["ledger"],
                "plies": [
                    ex["ledger"]["plies"][0],
                    {**ex["ledger"]["plies"][1], "source": "search"},
                ],
            },
            {},
        )
        assert m_search and m_search != m_ref

        cmp = s.compare_lines(game, 3, length=3, candidates=["exd5", "Nc3"])
        for name, line in cmp["lines"].items():
            if name == "candidates":
                for cand in line:
                    assert set(cand["ledger"]) == {"captured", "net", "standing", "end"}
                    if cand["moves"]:
                        assert cand["material_ref"].startswith("m")
                        assert HANDLE.fullmatch(cand["material_ref"])
            else:
                assert set(line["ledger"]) == {"captured", "net", "standing", "end"}
                if line["moves"]:
                    assert line["material_ref"].startswith("m")
                    assert HANDLE.fullmatch(line["material_ref"])

        end_stand = ex["ledger"]["standing"]["end"]["white_minus_black"]
        answer = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[
                {"text": "이 수는 판정을 받는다.", "class": "sourced", "cites": [d3["judgement"]]},
                {
                    "text": f"후속 진행 끝에서 백 기준 형세는 {end_stand}점이다.",
                    "class": "sourced",
                    "cites": [m_ref],
                },
            ],
        )
        assert answer["accepted"], answer
    finally:
        s.close()


def test_squares_and_facts_atomic_b_handles_keep_f_refused(tmp_path) -> None:
    s = session(tmp_path)
    try:
        game = s.open_game(pgn=GAME, plies="1-3")["game"]
        d3 = s.ply(game, 3)

        sq = s.squares(game, {"ply": 2, "at": "after"}, ["d5", "a3"])
        by_sq = {e["square"]: e for e in sq["squares"]}
        d5_ref = by_sq["d5"].get("ref")
        assert isinstance(d5_ref, str) and d5_ref.startswith("b") and HANDLE.fullmatch(d5_ref)
        assert "ref" not in by_sq["a3"]

        det = s.detail(game, d5_ref)
        assert det["kind"] == "board_item"
        assert det["item"]["entry"]["square"] == "d5"
        assert det["item"]["propositions"]
        assert "changed_by_move" not in det["item"]["entry"]

        # Same square queried by `from_root` returns the same `b` handle cleanly without drift.
        sq_root = s.squares(game, {"from_root": ["e2e4", "d7d5"]}, ["d5"])
        assert sq_root["squares"][0]["ref"] == d5_ref
        assert "changed_by_move" in by_sq["d5"]
        assert "changed_by_move" not in sq_root["squares"][0]

        f_ans = s.facts(game, {"ply": 2, "at": "after"}, families=["status", "pawns", "patterns"])
        citable = f_ans.get("citable") or []
        assert citable and all(
            isinstance(c.get("ref"), str) and c["ref"].startswith("b") for c in citable
        )

        # Standalone `f` handle remains refused; atomic `b` handle is accepted.
        f_ref = f_ans["families"]["status"]["ref"]
        bad = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[
                {"text": "판정.", "class": "sourced", "cites": [d3["judgement"]]},
                {"text": "상태 기록.", "class": "sourced", "cites": [f_ref]},
            ],
        )
        assert not bad["accepted"]

        good = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[
                {"text": "판정.", "class": "sourced", "cites": [d3["judgement"]]},
                {"text": "d5 폰의 관계.", "class": "sourced", "cites": [d5_ref]},
            ],
        )
        assert good["accepted"], good
    finally:
        s.close()


def test_frames_v7_m_handle_and_search_backed_segment_slicing() -> None:
    x_ref = f"x1.{_hex24('a')}"
    m_ref = f"m1.{_hex24('b')}"
    book = {
        "plies": [
            {"ply": 1, "side": "white", "san": "exd5", "source": "agent", "standing_white": 3},
            {"ply": 2, "side": "black", "san": "Nxd5", "source": "agent", "standing_white": -1},
            {"ply": 3, "side": "white", "san": "Nf3", "source": "search", "standing_white": -1},
        ],
        "net": {"white": 0, "black": -3},
        "standing": {
            "start": {"white_minus_black": 2},
            "end": {"white_minus_black": -1, "leader_at_end": "black"},
        },
        "captured": {"by_white": [], "by_black": []},
    }
    m_item = {"line": x_ref, "from": 0, "to": 2, "side": "black", "balance": -3, "ledger": book}
    records = {m_ref: ("material", m_item)}

    assert m_ref in frames.refs_needed(
        {"sentences": [{"text": "이 수순에서 흑은 3점을 잃는다.", "cites": [m_ref]}]}
    )

    ok = frames.check(
        {"sentences": [{"text": "이 수순에서 흑은 3점을 잃는다.", "cites": [m_ref]}]},
        records,
        frames.FRAMES_V7,
    )
    assert ok["held"] == [] and ok["uncheckable"] == []

    # Citing both `m1` and its underlying `x1` must not trigger duplicate-line `uncheckable`.
    both = frames.check(
        {"sentences": [{"text": "이 수순에서 흑은 3점을 잃는다.", "cites": [m_ref, x_ref]}]},
        records | {x_ref: ("explored_line", {"ledger": book})},
        frames.FRAMES_V7,
    )
    assert both["held"] == [] and both["uncheckable"] == []

    bad = frames.check(
        {"sentences": [{"text": "이 수순에서 백이 3점 앞선다.", "cites": [m_ref]}]},
        records,
        frames.FRAMES_V7,
    )
    assert [h["rule"] for h in bad["held"]] == ["F1"]

    # F4 (crossover) and F5 (no_change) also hold on `m` handles alone and with `x`.
    f5_solo = frames.check(
        {"sentences": [{"text": "물질 변화가 없다.", "cites": [m_ref]}]},
        records,
        frames.FRAMES_V7,
    )
    f5_both = frames.check(
        {"sentences": [{"text": "물질 변화가 없다.", "cites": [m_ref, x_ref]}]},
        records | {x_ref: ("explored_line", {"ledger": book})},
        frames.FRAMES_V7,
    )
    f4_solo = frames.check(
        {"sentences": [{"text": "우위가 백 쪽으로 넘어간다.", "cites": [m_ref]}]},
        records,
        frames.FRAMES_V7,
    )
    f4_both = frames.check(
        {"sentences": [{"text": "우위가 백 쪽으로 넘어간다.", "cites": [m_ref, x_ref]}]},
        records | {x_ref: ("explored_line", {"ledger": book})},
        frames.FRAMES_V7,
    )
    assert [h["rule"] for h in f5_solo["held"]] == ["F5"]
    assert [h["rule"] for h in f5_both["held"]] == ["F5"]
    assert [h["rule"] for h in f4_solo["held"]] == ["F4"]
    assert [h["rule"] for h in f4_both["held"]] == ["F4"]

    # Ledger-less comparison `x_ref` + `m_ref` still checks F1/F4/F5 via `m_ref`'s ledger.
    no_ledger_x = {"plies": book["plies"][:2], "start": {"fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 1"}}
    for text, expected_rule in (
        ("이 수순에서 백이 3점 앞선다.", "F1"),
        ("우위가 백 쪽으로 넘어간다.", "F4"),
        ("물질 변화가 없다.", "F5"),
    ):
        res = frames.check(
            {"sentences": [{"text": text, "cites": [m_ref, x_ref]}]},
            records | {x_ref: ("explored_line", no_ledger_x)},
            frames.FRAMES_V7,
        )
        assert [h["rule"] for h in res["held"]] == [expected_rule]

    # Direct `j` handle citations run F3 grade checks in v7.
    j_ref = f"j1.{_hex24('9')}"
    j_rec = {j_ref: ("judgement", {"grade": "blunder", "label": None, "move": {"san": "exd5"}})}
    assert frames.judgements_needed(
        {"sentences": [{"text": "이 수는 실수다.", "cites": [j_ref]}]}
    ) == {j_ref}
    f3_bad = frames.check(
        {"sentences": [{"text": "이 수는 실수다.", "cites": [j_ref]}]},
        j_rec,
        frames.FRAMES_V7,
    )
    f3_ok = frames.check(
        {"sentences": [{"text": "이 수는 블런더다.", "cites": [j_ref]}]},
        j_rec,
        frames.FRAMES_V7,
    )
    assert [h["rule"] for h in f3_bad["held"]] == ["F3"]
    assert f3_ok["held"] == []

    # Segment 0..2 has only `agent` plies; trailing ply 3 is `search`, so `_search_backed` is False.
    assert frames._search_backed([], [m_ref], records) is False
    search_m = m_item | {
        "ledger": book | {"plies": [{**book["plies"][0], "source": "search"}, *book["plies"][1:]]}
    }
    assert frames._search_backed([], [m_ref], {m_ref: ("material", search_m)}) is True


def test_rev20_prompts_tools_check_and_render() -> None:
    msgs = harness.ALL_MESSAGES[20]
    fmt_args = {
        "write": {"move": "2.exd5", "how": "통과했어", "facts": "FACTS", "checked": "CHECKED", "digest": "DIGEST"},
        "task": {"game_id": "g1", "moments": "2.exd5"},
        "facts": {"move": "2.exd5"},
        "retry": {"move": "2.exd5", "problems": "p"},
        "check": {"move": "2.exd5", "problems": "p"},
        "submit": {"move": "2.exd5", "how": "통과했어"},
        "gate": {"ply": "3"},
        "unsubmitted": {"move": "2.exd5", "ply": 3},
        "held": {"problems": "p"},
        "story": {"story": "s"},
        "notes": {"notes": "n"},
        "refused_detail": {"tool": "detail", "size": 100},
        "refused_length": {"tool": "explore", "size": 100},
        "refused_overview": {"tool": "game_overview", "size": 100},
        "refused_facts": {"tool": "facts", "size": 100},
        "refused_other": {"tool": "detail", "size": 100},
        "tier1_task": {"count": 1, "game_id": "g1", "moves": "3.c4 (ply 5)"},
        "tier1_story": {"story": "s"},
        "tier1_digest": {"move": "3.c4", "ply": 5, "digest": "d"},
        "tier1_gate": {"ply": "5"},
        "tier1_unsubmitted": {"ply": "5"},
        "tier1_refused": {"tool": "detail", "size": 100},
    }
    for key, kwargs in fmt_args.items():
        assert isinstance(msgs[key].format(**kwargs), str)

    base_tools = [
        {"type": "function", "function": {"name": "detail", "parameters": {"properties": {"ref": {}}}}},
        {
            "type": "function",
            "function": {
                "name": "submit_commentary",
                "parameters": {
                    "required": ["game", "agent", "propositions", "sentences"],
                    "properties": {
                        "game": {},
                        "agent": {},
                        "propositions": {},
                        "states": {},
                        "sentences": {},
                    },
                },
            },
        },
    ]
    t2 = harness._codes_only_tools(base_tools, tier=2)
    t1 = harness._codes_only_tools(base_tools, tier=1)
    assert t2[0] == base_tools[0]
    assert set(t2[1]["function"]["parameters"]["properties"]) == {"ply", "sentences"}
    assert set(t1[1]["function"]["parameters"]["properties"]) == {"items"}

    b_ref = f"b3.{_hex24('c')}"
    f_ref = f"f1.{_hex24('d')}"
    x_ref = f"x1.{_hex24('e')}"
    m_ref = f"m1.{_hex24('f')}"
    s_ref = f"s2.{_hex24('1')}"
    k_ref = f"k1.{_hex24('2')}"

    board_entry = {
        "square": "f7",
        "piece": "black pawn on f7",
        "attackers": [{"piece": "Ng5"}],
        "defenders": [{"piece": "Kg8"}],
        "absolutely_pinned": {"pinner": "Bb5"},
    }
    verdict, _ = harness.check_claim(
        {"kind": "defenders", "ref": b_ref, "square": "f7", "value": ["Kg8"]},
        "board_item",
        {"entry": board_entry},
    )
    assert verdict == "agrees"
    wrong_sq, _ = harness.check_claim(
        {"kind": "defenders", "ref": b_ref, "square": "e7", "value": ["Kg8"]},
        "board_item",
        {"entry": board_entry},
    )
    assert wrong_sq == "unbacked"

    line_summary = harness._summary(
        "explored_line",
        {
            "start": {"fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 1"},
            "plies": [],
            "ledger": {
                "ref": m_ref,
                "plies": [],
                "net": {"white": 0, "black": 0},
                "standing": {"start": {"white_minus_black": 0}, "end": {"white_minus_black": 0}},
                "captured": {"by_white": [], "by_black": []},
            },
        },
        {"kind": "line_net", "ref": x_ref},
    )
    assert line_summary["material_ref"] == m_ref

    checked = [
        {"n": 1, "claim": {"kind": "line_net", "ref": x_ref}, "record": line_summary},
        {
            "n": 2,
            "claim": {"kind": "defenders", "ref": f_ref, "square": "f7"},
            "record": board_entry,
        },
        {
            "n": 3,
            "claim": {"kind": "better_for_mover", "ref": k_ref},
            "record": [
                {
                    "move": "1...e5",
                    "rank": 1,
                    "for_mover": "+0.45",
                    "vs_played": "+0.20",
                    "white_view": "-0.45",
                    "score_ref": s_ref,
                }
            ],
        },
    ]
    legacy = harness.render_checked(checked)
    assert x_ref in legacy and f_ref in legacy and "물질 코드" not in legacy
    assert "두는 쪽 기준 순위 1. 1...e5 (+0.45, 둔 수 대비 +0.20)" in legacy
    assert "Ng5" in legacy and "Kg8" in legacy and "Bb5" in legacy
    coded = harness.render_checked(
        checked,
        codes_only=True,
        square_refs={("posA", "f7"): b_ref},
        ref_positions={f_ref: "posA"},
    )
    assert "물질 코드: m1" in coded
    assert "인용코드: b3" in coded
    assert "백 기준 -0.45 [코드: s2]" in coded and "후보 평가:" in coded
    assert "+0.45" not in coded and "+0.20" not in coded and "순위 1." not in coded
    assert "백 나이트 g5" in coded and "백 킹 g8" in coded and "백 비숍 b5" in coded
    assert "Ng5" not in coded and "Kg8" not in coded and "Bb5" not in coded
    assert x_ref not in coded and b_ref not in coded

    # Rendered square prose uses square tokens that pass S3 sentence checks under the `b` handle.
    from calliope.agent.sentences import Allowed, check_sentences

    allowed_b = Allowed()
    allowed_b.squares |= {"f7", "g5", "g8", "b5"}
    sq_problems = check_sentences(
        "ko",
        [
            {
                "text": "f7 칸의 흑 폰을 백 나이트 g5가 공격하고 백 킹 g8이 수비한다.",
                "class": "sourced",
                "cites": ["b3"],
            }
        ],
        {"b3": allowed_b},
    )
    assert sq_problems == []

    # Cross-position square code is omitted; comparison material_ref still surfaces via line_materials.
    f_other = f"f2.{_hex24('9')}"
    cross_checked = [
        {"n": 1, "claim": {"kind": "line_net", "ref": x_ref}, "record": {"moves": ["e4"], "net": {"white": 0, "black": 0}, "standing": {"start": {"white_minus_black": 0}, "end": {"white_minus_black": 0, "leader_at_end": "level"}}, "captured": {"by_white": [], "by_black": []}}},
        {"n": 2, "claim": {"kind": "defenders", "ref": f_other, "square": "f7"}, "record": board_entry},
    ]
    cross = harness.render_checked(
        cross_checked,
        codes_only=True,
        square_refs={(f_ref, "f7"): b_ref, (("e2e4",), "f7"): b_ref},
        ref_positions={f_ref: ("e2e4",), f_other: ("d2d4",)},
        line_materials={x_ref: m_ref},
    )
    assert "물질 코드: m1" in cross
    assert "인용코드: b3" not in cross and "f… 코드는 단독 인용 불가" in cross


def _reply(content=None, calls=()):
    msg = {"content": content}
    if calls:
        msg["tool_calls"] = [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)
        ]
    return rx_model.Reply(
        message=msg, usage={"input_tokens": 10, "output_tokens": 5, "cost": 0.001}, body_fields=[]
    )


class _Model:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.tools = []

    def count(self, messages, tools, tool_choice=None):
        return 500

    def complete(self, messages, tools, tool_choice=None):
        self.requests.append(json.loads(json.dumps(messages)))
        self.tools.append([t["function"] for t in tools or []])
        return self.replies.pop(0)


def test_rev20_gate_and_loop_end_to_end(tmp_path, monkeypatch) -> None:
    info20 = rx_run._harness_info(
        SimpleNamespace(arm="H", harness_revision=20, harness_guide=None)
    )
    info19 = rx_run._harness_info(
        SimpleNamespace(arm="H", harness_revision=19, harness_guide=None)
    )
    assert info20["harness_codes_only"] is True
    assert info20["harness_frames"] == frames.FRAMES_V7
    assert info20["harness_guide"] == "harness_guide_v4"
    assert info20["harness_tier1"] == "harness_tier1_v5"
    assert info19["harness_codes_only"] is False

    # Wrong explicit game ID stays blocked even in codes-only mode.
    gate = harness.Gate(None, harness.Game(GAME), None, "g")
    gate.codes_only = True
    gate.phase, gate.current_ply = "submit", 3
    assert gate.allows({"game": "wrong", "ply": 3, "sentences": []})[0] is False

    # Position-exact square ref mapping and compare_lines `material_ref` capture in Gate._learn.
    f_pos_a = f"f8.{_hex24('a')}"
    f_pos_b = f"f9.{_hex24('b')}"
    b_pos_b = f"b9.{_hex24('c')}"
    cmp_x = f"x9.{_hex24('d')}"
    cmp_m = f"m9.{_hex24('e')}"
    gate._learn(
        "facts",
        {},
        json.dumps({"position": {"from_root": ["e2e4"]}, "families": {"pieces": {"ref": f_pos_a}}}),
    )
    gate._learn(
        "squares",
        {},
        json.dumps(
            {
                "position": {"from_root": ["d2d4"]},
                "refs": {"pieces": f_pos_b},
                "squares": [{"square": "d5", "ref": b_pos_b}],
            }
        ),
    )
    gate._learn(
        "compare_lines",
        {},
        json.dumps(
            {
                "lines": {
                    "played": {"ref": cmp_x, "material_ref": cmp_m},
                    "candidates": [],
                }
            }
        ),
    )
    assert gate.line_materials[cmp_x] == cmp_m
    leak_check = harness.render_checked(
        [{"n": 1, "claim": {"kind": "defenders", "ref": f_pos_a, "square": "d5"}, "record": {"square": "d5", "piece": "p", "attackers": [], "defenders": []}}],
        codes_only=True,
        square_refs=gate.square_refs,
        ref_positions=gate.ref_positions,
        line_materials=gate.line_materials,
    )
    assert "인용코드:" not in leak_check and "f… 코드는 단독 인용 불가" in leak_check
    gate.new_moment()

    j3 = f"j1.{_hex24('1')}"
    x1 = f"x1.{_hex24('2')}"
    m1 = f"m1.{_hex24('3')}"
    b3 = f"b3.{_hex24('4')}"
    f1 = f"f1.{_hex24('5')}"
    j6 = f"j2.{_hex24('6')}"
    s6 = f"s1.{_hex24('7')}"
    k6 = f"k1.{_hex24('8')}"

    monkeypatch.setattr(
        frames,
        "check",
        lambda args, records, version=None: {
            "held": [],
            "uncheckable": [],
            "ambiguous": [],
            "search_numbers": 0,
            "version": version,
        },
    )

    fen = "4k3/8/8/8/8/8/8/4K3 w - - 0 1"
    records = {
        x1: (
            "explored_line",
            {
                "start": {"fen": fen},
                "plies": [],
                "ledger": {
                    "ref": m1,
                    "plies": [],
                    "net": {"white": 0, "black": 0},
                    "standing": {
                        "start": {"white_minus_black": 0},
                        "end": {"white_minus_black": 0, "leader_at_end": "level"},
                    },
                    "captured": {"by_white": [], "by_black": []},
                },
            },
        ),
        b3: (
            "board_item",
            {
                "square": "d5",
                "piece": "black pawn on d5",
                "entry": {
                    "square": "d5",
                    "piece": "black pawn on d5",
                    "attackers": [{"piece": "Pe4"}],
                    "defenders": [],
                },
            },
        ),
    }

    class _StubServer:
        def __init__(self):
            self.calls = []
            self.submits = []

        async def call_tool(self, name, arguments):
            self.calls.append((name, arguments))
            if name == "game_overview":
                lines = [
                    {"ply": p, "move": f"m{p}", "grade": "inaccuracy" if p == 6 else "best", "loss": 80 if p == 6 else 0}
                    for p in range(1, 11)
                ]
                lines[2] = {"ply": 3, "move": "2.exd5", "grade": "blunder", "loss": 300}
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"lines": lines}))],
                    isError=False,
                )
            if name == "ply":
                ply = arguments["ply"]
                payload = (
                    {"judgement": j3}
                    if ply == 3
                    else {"judgement": j6, "lines": {"best": {"ref": s6, "score_text": "+0.40"}}}
                )
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                    isError=False,
                )
            if name == "squares":
                payload = {
                    "refs": {"pieces": f1},
                    "squares": [{"square": "d5", "piece": "black pawn on d5", "ref": b3}],
                }
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                    isError=False,
                )
            if name == "explore":
                payload = {"ref": x1, "ledger": {"ref": m1}}
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                    isError=False,
                )
            if name == "detail":
                kind, item = records.get(arguments["ref"], (None, None))
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"kind": kind, "item": item}))],
                    isError=kind is None,
                )
            if name == "submit_commentary":
                self.submits.append(arguments)
                if "items" in arguments:
                    resp = {"items": [{"index": i, "outcome": "accepted"} for i in range(len(arguments["items"]))]}
                else:
                    resp = {"accepted": True}
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps(resp))],
                    isError=False,
                )
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")], isError=False)

    claims_json = json.dumps(
        {
            "claims": [
                {"kind": "line_net", "ref": "x1", "side": "white", "value": 0},
                {"kind": "defenders", "ref": "b3", "square": "d5", "value": []},
            ]
        }
    )
    pass_judge = _reply(json.dumps({"pass": True, "problems": []}))
    agent = _Model(
        [
            _reply(calls=[("squares", {"game": "g", "ply": 3, "squares": ["d5"]}), ("explore", {"game": "g", "ply": 3, "moves": ["exd5"]})]),
            _reply(f"FACTS\n```json\n{claims_json}\n```"),
            _reply(calls=[("detail", {"game": "g", "ref": "x1"})]),
            _reply(
                calls=[
                    (
                        "submit_commentary",
                        {
                            "ply": 3,
                            "sentences": [
                                {"text": "d5 칸 수비가 없다.", "class": "sourced", "cites": ["b3", "m1", f1]}
                            ],
                        },
                    )
                ]
            ),
            _reply("done"),
            _reply(
                calls=[
                    (
                        "submit_commentary",
                        {
                            "items": [
                                {
                                    "ply": 6,
                                    "sentences": [
                                        {
                                            "text": "6수 부정확.",
                                            "class": "sourced",
                                            "cites": ["s1", k6],
                                        }
                                    ],
                                }
                            ]
                        },
                    )
                ]
            ),
        ]
    )
    spec = rx_run.RunSpec(
        arm="H",
        set_name="validation",
        game="g",
        pgn=GAME,
        moments=[3],
        base=tmp_path,
        records=tmp_path,
        work=tmp_path,
        game_id="g",
        harness_revision=20,
    )
    log = rx_run.AgentLog(tmp_path / "RUN20" / "agent.jsonl", "RUN20")
    server = _StubServer()
    messages = [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "TASK"}]
    totals = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0}
    reason = anyio.run(
        harness.harness_loop,
        server,
        agent,
        messages,
        [
            {"type": "function", "function": {"name": n, "parameters": {"properties": {}}}}
            for n in ("ply", "squares", "explore", "detail", "submit_commentary")
        ],
        spec,
        log,
        totals,
        rx_run._loop,
        _Model([pass_judge]),
        [(3, "2.exd5")],
    )
    log.close()
    assert reason == "done"

    # Writer sees short `[물질 코드: m1]` / `[인용코드: b3]` and minimal submit schema.
    writer_msg = agent.requests[2][-1]["content"]
    assert "물질 코드: m1" in writer_msg and "인용코드: b3" in writer_msg
    t2_submit_schema = next(f for f in agent.tools[2] if f["name"] == "submit_commentary")["parameters"]
    assert set(t2_submit_schema["properties"]) == {"ply", "sentences"}

    # Short ref `detail("x1")` resolved before reaching server.
    assert any(name == "detail" and args["ref"] == x1 for name, args in server.calls)

    # Tier 2 submit auto-filled `game`, `agent`, `j3`, resolved `b3`/`m1`, dropped `f1`.
    assert len(server.submits) == 2
    t2_sub = server.submits[0]
    assert t2_sub["game"] == "g" and t2_sub["agent"] == {"name": "commentator"}
    assert set(t2_sub["sentences"][0]["cites"]) == {b3, m1, j3}

    # Tier 1 submit received minimal schema and resolved `s1`, injected `j6`, dropped `k6`.
    t1_submit_schema = next(f for f in agent.tools[5] if f["name"] == "submit_commentary")["parameters"]
    assert set(t1_submit_schema["properties"]) == {"items"}
    t1_sub = server.submits[1]
    assert t1_sub["game"] == "g" and t1_sub["agent"] == {"name": "commentator"}
    assert set(t1_sub["items"][0]["sentences"][0]["cites"]) == {s6, j6}


def test_rev20_provenance_isolation_and_comparison_source(tmp_path) -> None:
    from tools.rx import evidence

    x_ref = f"x1.{_hex24('a')}"
    m_agent = f"m1.{_hex24('a')}"
    m_search = f"m2.{_hex24('a')}"
    k_ref = f"k1.{_hex24('b')}"
    s_ref = f"s2.{_hex24('c')}"

    # 1. `evidence.render` and `Run.origin` preserve each `m` handle's own origins via `by_handle`.
    tools_lines = [
        {
            "seq": 1,
            "type": "handle",
            "ref": x_ref,
            "kind": "explored_line",
            "address": {"from": ["e2e4", "d7d5"], "moves": ["g1f3", "b8c6"]},
        },
        {"seq": 2, "type": "origin", "ref": x_ref, "plies_origin": ["agent", "agent"]},
        {
            "seq": 3,
            "type": "handle",
            "ref": m_agent,
            "kind": "material",
            "address": {
                "from": ["e2e4", "d7d5"],
                "moves": ["g1f3", "b8c6"],
                "origins": ["agent", "agent"],
            },
        },
        {"seq": 4, "type": "origin", "ref": x_ref, "plies_origin": ["agent", "search"]},
        {
            "seq": 5,
            "type": "handle",
            "ref": m_search,
            "kind": "material",
            "address": {
                "from": ["e2e4", "d7d5"],
                "moves": ["g1f3", "b8c6"],
                "origins": ["agent", "search"],
            },
        },
    ]
    (tmp_path / "tools.jsonl").write_text(
        "\n".join(json.dumps(line) for line in tools_lines) + "\n", encoding="utf-8"
    )
    run = evidence.Run(tmp_path)
    assert run.origin(m_agent) == "agent"
    assert run.origin(m_search) == "search"
    base_prop = {"kind": "material", "line": x_ref, "from": 0, "to": 2, "side": "white", "balance": 0}
    assert evidence.render(base_prop | {"by_handle": m_agent}, run, before=6)["origin"] == "agent"
    assert evidence.render(base_prop | {"by_handle": m_search}, run, before=6)["origin"] == "search"
    assert evidence.render(base_prop, run, before=6)["origin"] == "search"

    # 2. `frames_v7` keeps per-sentence and per-handle ledgers separate even on shared `x_ref`.
    agent_book = {
        "plies": [
            {"ply": 1, "side": "white", "san": "Nf3", "source": "agent", "standing_white": 0},
            {"ply": 2, "side": "black", "san": "Nc6", "source": "agent", "standing_white": 0},
        ],
        "net": {"white": 0, "black": 0},
        "standing": {"start": {"white_minus_black": 0}, "end": {"white_minus_black": 0}},
        "captured": {"by_white": [], "by_black": []},
    }
    search_book = agent_book | {
        "plies": [agent_book["plies"][0], {**agent_book["plies"][1], "source": "search"}]
    }
    res = frames.check(
        {
            "sentences": [
                {"text": "이 수순에서는 백이 0점을 얻는다.", "cites": [m_search]},
                {"text": "이 수순에서도 백이 0점을 얻는다.", "cites": [m_agent]},
            ]
        },
        {
            m_search: (
                "material",
                {"line": x_ref, "from": 0, "to": 2, "side": "white", "balance": 0, "ledger": search_book},
            ),
            m_agent: (
                "material",
                {"line": x_ref, "from": 0, "to": 2, "side": "white", "balance": 0, "ledger": agent_book},
            ),
        },
        frames.FRAMES_V7,
    )
    assert res["search_numbers"] == 1

    # 3. `_summary` and `render_checked(..., codes_only=True)` distinguish search vs analysis scores.
    cmp_item = {
        "ranking": {
            "source": "search",
            "moves": [
                {
                    "move": "2.Nf3",
                    "rank": 1,
                    "for_mover": "+0.20",
                    "vs_played": "+0.00",
                    "white_view": "+0.20",
                    "score_ref": s_ref,
                }
            ],
        }
    }
    summary = harness._summary("comparison", cmp_item, {"kind": "better_for_mover", "ref": k_ref})
    assert summary[0]["source"] == "search"
    rendered_search = harness.render_checked(
        [{"n": 1, "claim": {"kind": "better_for_mover", "ref": k_ref}, "record": summary}],
        codes_only=True,
    )
    assert "별도 탐색 백 기준 +0.20 [코드: s2]" in rendered_search
    rendered_analysis = harness.render_checked(
        [
            {
                "n": 1,
                "claim": {"kind": "better_for_mover", "ref": k_ref},
                "record": [{**summary[0], "source": "analysis", "white_view": "-0.45"}],
            }
        ],
        codes_only=True,
    )
    assert "본 분석 백 기준 -0.45 [코드: s2]" in rendered_analysis

    # 4. Candidate search score includes `move_ref` (`x...`) when ranking uses search/board.
    cand_x = f"x4.{_hex24('d')}"
    cand_cmp = {
        "lines": {"candidates": [{"move": "Nc3", "moves": ["Nc3"], "ref": cand_x}]},
        "ranking": {
            "source": "search",
            "moves": [
                {
                    "move": "2.Nc3",
                    "rank": 1,
                    "for_mover": "+0.20",
                    "vs_played": "+0.10",
                    "white_view": "+0.20",
                    "score_ref": s_ref,
                }
            ],
        },
    }
    cand_summary = harness._summary("comparison", cand_cmp, {"kind": "better_for_mover", "ref": k_ref})
    assert cand_summary[0]["move_ref"] == cand_x
    rendered_cand = harness.render_checked(
        [{"n": 1, "claim": {"kind": "better_for_mover", "ref": k_ref}, "record": cand_summary}],
        codes_only=True,
    )
    assert "[평가 코드: s2, 수 코드: x4]" in rendered_cand

    # 5. `render_checked` preserves record's own `material_ref` over conflicting `line_materials`,
    #    and falls back to `line_materials` when the record has no material code.
    line_rec = {
        "moves": ["2.Nf3"],
        "material_ref": m_agent,
        "net": {"white": 0, "black": 0},
        "standing": {"start": {"white_minus_black": 0}, "end": {"white_minus_black": 0, "leader_at_end": "level"}},
        "captured": {"by_white": [], "by_black": []},
    }
    rendered_own = harness.render_checked(
        [{"n": 1, "claim": {"kind": "line_net", "ref": x_ref}, "record": line_rec}],
        codes_only=True,
        line_materials={x_ref: m_search},
    )
    assert "물질 코드: m1" in rendered_own and "물질 코드: m2" not in rendered_own

    no_mat_rec = {k: v for k, v in line_rec.items() if k != "material_ref"}
    rendered_fallback = harness.render_checked(
        [{"n": 1, "claim": {"kind": "line_net", "ref": x_ref}, "record": no_mat_rec}],
        codes_only=True,
        line_materials={x_ref: m_search},
    )
    assert "물질 코드: m2" in rendered_fallback


def test_rev20_stored_commentary_preserves_distinct_m_origins(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CALLIOPE_STANDING_NUMBERS", "1")
    s = session(tmp_path)
    try:
        game = s.open_game(pgn=GAME, plies="1-3")["game"]
        d3 = s.ply(game, 3)
        ex = s.explore(game, {"ply": 2, "at": "after"}, ["Nf3", "Nc6"])
        m_agent = ex["ledger"]["ref"]
        g_obj = s.game(game)
        m_search = s._serve_material(
            g_obj,
            ex["ref"],
            tuple(ex["start"]["from_root"]),
            ex["end"]["from_root"][len(ex["start"]["from_root"]) :],
            "agent",
            {
                **ex["ledger"],
                "plies": [
                    ex["ledger"]["plies"][0],
                    {**ex["ledger"]["plies"][1], "source": "search"},
                ],
            },
            {},
        )
        assert m_search and m_search != m_agent

        end_stand = ex["ledger"]["standing"]["end"]["white_minus_black"]
        sent = [
            {"text": "이 수는 판정을 받는다.", "class": "sourced", "cites": [d3["judgement"]]},
            {"text": f"끝에서 백 기준 형세는 {end_stand}점이다.", "class": "sourced", "cites": [m_agent]},
        ]
        res1 = s.submit_commentary(game, ply=3, agent={"name": "t"}, sentences=sent)
        res2 = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[sent[0], {**sent[1], "cites": [m_search]}],
        )
        assert res1["accepted"] and not res1.get("duplicate")
        assert res2["accepted"] and not res2.get("duplicate")
        assert res1["id"] != res2["id"]

        stored = s.commentary(game, 3)["commentaries"]
        assert len(stored) == 2
        latest_sources = stored[0]["propositions"][1]["sources"]
        assert any(
            src.get("kind") == "material" and (src.get("address") or {}).get("origins") == ["agent", "search"]
            for src in latest_sources
        )
    finally:
        s.close()



def test_rev20_per_side_m_handles_and_opposite_sign_deltas(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CALLIOPE_STANDING_NUMBERS", "1")
    s = session(tmp_path)
    try:
        game = s.open_game(pgn=GAME, plies="1-3")["game"]
        d3 = s.ply(game, 3)

        # `2.exd5` captures Black's d5 pawn -> white net +1, black net -1.
        ex = s.explore(game, {"ply": 2, "at": "after"}, ["exd5"])
        side_refs = ex["ledger"].get("side_refs") or {}
        m_white = side_refs.get("white")
        m_black = side_refs.get("black")
        assert isinstance(m_white, str) and m_white.startswith("m")
        assert isinstance(m_black, str) and m_black.startswith("m")
        assert m_white != m_black
        assert ex["ledger"]["ref"] == m_white  # White moves first in `2.exd5`

        cmp = s.compare_lines(game, 3, length=2, candidates=["Nf3"])
        for name, line in cmp["lines"].items():
            items = line if name == "candidates" else [line]
            for item in items:
                if item.get("moves"):
                    assert set(item["ledger"]) == {"captured", "net", "standing", "end"}
                    assert set(item.get("material_refs") or {}) == {"white", "black"}

        # `render_checked` tags each side's signed delta with that side's `m` handle and prefers `line_materials`.
        x_ref = ex["ref"]
        m_w2 = f"m8.{_hex24('w')}"
        m_b2 = f"m9.{_hex24('b')}"
        rendered = harness.render_checked(
            [
                {
                    "n": 1,
                    "claim": {"kind": "line_net", "ref": x_ref},
                    "record": {
                        "moves": ["2.exd5"],
                        "material_refs": {"white": m_white, "black": m_black},
                        "net": {"white": 1, "black": -1},
                        "standing": {
                            "start": {"white_minus_black": 0},
                            "end": {"white_minus_black": 1, "leader_at_end": "white"},
                        },
                        "captured": {"by_white": [], "by_black": []},
                    },
                }
            ],
            codes_only=True,
        )
        w_short, b_short = m_white.split(".")[0], m_black.split(".")[0]
        assert f"백 +1 [물질 코드: {w_short}]" in rendered
        assert f"흑 -1 [물질 코드: {b_short}]" in rendered

        # Conflicting `line_materials` never overrides `record`'s own `material_refs`; fallback works
        # only when `record` omits material refs.
        kept_own = harness.render_checked(
            [
                {
                    "n": 1,
                    "claim": {"kind": "line_net", "ref": x_ref},
                    "record": {
                        "moves": ["2.exd5"],
                        "material_refs": {"white": m_white, "black": m_black},
                        "net": {"white": 1, "black": -1},
                        "standing": {
                            "start": {"white_minus_black": 0},
                            "end": {"white_minus_black": 1, "leader_at_end": "white"},
                        },
                        "captured": {"by_white": [], "by_black": []},
                    },
                }
            ],
            codes_only=True,
            line_materials={x_ref: {"white": m_w2, "black": m_b2}},
        )
        assert f"백 +1 [물질 코드: {w_short}]" in kept_own and "m8" not in kept_own

        overridden = harness.render_checked(
            [
                {
                    "n": 1,
                    "claim": {"kind": "line_net", "ref": x_ref},
                    "record": {
                        "moves": ["2.exd5"],
                        "net": {"white": 1, "black": -1},
                        "standing": {
                            "start": {"white_minus_black": 0},
                            "end": {"white_minus_black": 1, "leader_at_end": "white"},
                        },
                        "captured": {"by_white": [], "by_black": []},
                    },
                }
            ],
            codes_only=True,
            line_materials={x_ref: {"white": m_w2, "black": m_b2}},
        )
        assert "백 +1 [물질 코드: m8]" in overridden
        assert "흑 -1 [물질 코드: m9]" in overridden

        # Opposite signed delta `-1` fails under White's `m` handle and passes under Black's.
        wrong_side = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[
                {"text": "이 수는 판정을 받는다.", "class": "sourced", "cites": [d3["judgement"]]},
                {"text": "이 수로 흑은 -1의 손해를 본다.", "class": "sourced", "cites": [m_white]},
            ],
        )
        assert not wrong_side["accepted"]

        both_sides = s.submit_commentary(
            game,
            ply=3,
            agent={"name": "t"},
            sentences=[
                {"text": "이 수는 판정을 받는다.", "class": "sourced", "cites": [d3["judgement"]]},
                {"text": "백은 +1을 얻는다.", "class": "sourced", "cites": [m_white]},
                {"text": "흑은 -1을 잃는다.", "class": "sourced", "cites": [m_black]},
            ],
        )
        assert both_sides["accepted"], both_sides
    finally:
        s.close()


def test_rev20_metrics_requested_matches_m_and_facts_tree_b_handles() -> None:
    from tools.rx import metrics

    exp_resolved = {"tool": "explore", "from": ["e2e4"], "moves": ["d7d5", "e4d5", "g8f6"]}
    m_ok = {
        "kind": "material",
        "address": {"from": ["e2e4"], "moves": ["d7d5", "e4d5", "g8f6"], "start": 0, "end": 3},
    }
    m_short = {
        "kind": "material",
        "address": {"from": ["e2e4"], "moves": ["d7d5", "e4d5"], "start": 0, "end": 1},
    }
    m_offset = {
        "kind": "material",
        "address": {"from": ["e2e4"], "moves": ["d7d5", "e4d5", "g8f6"], "start": 1, "end": 3},
    }
    assert metrics.requested(m_ok, exp_resolved) is True
    assert metrics.requested(m_short, exp_resolved) is False
    assert metrics.requested(m_offset, exp_resolved) is False

    facts_resolved = {"tool": "facts", "position": ["e2e4", "d7d5"], "families": ["exchange", "pawns"]}
    b_exchange = {
        "kind": "board_item",
        "source": {"kind": "facts_tree", "subject": ["e2e4", "d7d5"]},
        "address": {"propositions": [{"kind": "exposed", "position": ["e2e4", "d7d5"], "piece": "d5"}]},
    }
    b_pawn = {
        "kind": "board_item",
        "source": {"kind": "facts_tree", "subject": ["e2e4", "d7d5"]},
        "address": {"propositions": [{"kind": "file", "position": ["e2e4", "d7d5"], "file": "d"}]},
    }
    b_analysis = {
        "kind": "board_item",
        "source": {"kind": "analysis", "path": ["e2e4", "d7d5"]},
        "address": {"propositions": [{"kind": "exposed", "position": ["e2e4", "d7d5"], "piece": "d5"}]},
    }
    b_wrong_pos = {
        "kind": "board_item",
        "source": {"kind": "facts_tree", "subject": ["e2e4"]},
        "address": {"propositions": [{"kind": "exposed", "position": ["e2e4"], "piece": "e4"}]},
    }
    assert metrics.requested(b_exchange, facts_resolved) is True
    assert metrics.requested(b_pawn, facts_resolved) is True
    assert metrics.requested(b_analysis, facts_resolved) is False
    assert metrics.requested(b_wrong_pos, facts_resolved) is False


def test_rev20_tier0_follows_m_only_citation_and_slice(tmp_path, monkeypatch) -> None:
    x_full = {
        "start": {"from_root": ["e2e4", "d7d5", "e4d5"]},
        "end": {"from_root": ["e2e4", "d7d5", "e4d5", "g8f6", "g1f3", "f6d5"]},
    }
    assert harness._material_line_record({"from": 1, "to": 3}, x_full) == {
        "start": {"from_root": ["e2e4", "d7d5", "e4d5", "g8f6"]},
        "end": {"from_root": ["e2e4", "d7d5", "e4d5", "g8f6", "g1f3", "f6d5"]},
    }
    assert harness._material_line_record({"from": 0, "to": 5}, x_full) == {}
    pv_rec = {"pv": [{"uci": "d7d5"}, {"uci": "e4d5"}, {"uci": "g8f6"}]}
    assert len(harness._material_line_record({"from": 0, "to": 2}, pv_rec)["pv"]) == 2
    assert harness._material_line_record({"from": 1, "to": 3}, pv_rec) == {}

    # End-to-end Tier 0 generation inside `whole_game` when an accepted comment cites ONLY `m` (no `x`/`s`).
    j3 = f"j1.{_hex24('1')}"
    x1 = f"x1.{_hex24('2')}"
    m1 = f"m1.{_hex24('3')}"

    monkeypatch.setattr(
        frames,
        "check",
        lambda args, records, version=None: {
            "held": [],
            "uncheckable": [],
            "ambiguous": [],
            "search_numbers": 0,
            "version": version,
        },
    )

    records = {
        m1: ("material", {"line": x1, "from": 0, "to": 3, "side": "black", "balance": 0}),
        x1: ("explored_line", x_full),
    }

    class _Tier0Server:
        async def call_tool(self, name, arguments):
            if name == "game_overview":
                lines = [{"ply": p, "move": f"m{p}", "grade": "best", "loss": 0} for p in range(1, 11)]
                lines[2] = {"ply": 3, "move": "2.exd5", "grade": "blunder", "loss": 300}
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"lines": lines}))],
                    isError=False,
                )
            if name == "ply":
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"judgement": j3}))],
                    isError=False,
                )
            if name == "detail":
                kind, item = records.get(arguments["ref"], (None, None))
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"kind": kind, "item": item}))],
                    isError=kind is None,
                )
            if name == "submit_commentary":
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"accepted": True}))],
                    isError=False,
                )
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")], isError=False)

    claims_json = json.dumps({"claims": [{"kind": "score", "ref": m1, "favours": "neither"}]})
    # Make `check_claims` accept our dummy checked list directly via `detail` + bypass claim kind check.
    monkeypatch.setattr(
        harness,
        "check_claim",
        lambda claim, kind, item: ("agrees", {"side": "black", "balance": 0}),
    )
    agent = _Model(
        [
            _reply(f"FACTS\n```json\n{claims_json}\n```"),
            _reply(
                calls=[
                    (
                        "submit_commentary",
                        {
                            "ply": 3,
                            "sentences": [
                                {"text": "이 수순에서는 물질 변화가 없다.", "class": "sourced", "cites": [j3, m1]}
                            ],
                        },
                    )
                ]
            ),
            _reply("done"),
        ]
    )
    spec = rx_run.RunSpec(
        arm="H",
        set_name="validation",
        game="g",
        pgn=GAME,
        moments=[3],
        base=tmp_path,
        records=tmp_path,
        work=tmp_path,
        game_id="g",
        harness_revision=20,
    )
    log = rx_run.AgentLog(tmp_path / "RUN_T0" / "agent.jsonl", "RUN_T0")
    totals = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0}
    reason = anyio.run(
        harness.harness_loop,
        _Tier0Server(),
        agent,
        [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "TASK"}],
        [{"type": "function", "function": {"name": n, "parameters": {"properties": {}}}} for n in ("ply", "detail", "submit_commentary")],
        spec,
        log,
        totals,
        rx_run._loop,
        _Model([_reply(json.dumps({"pass": True, "problems": []}))]),
        [(3, "2.exd5")],
    )
    log.close()
    assert reason == "done"
    events = [json.loads(line) for line in (tmp_path / "RUN_T0" / "agent.jsonl").read_text("utf-8").splitlines()]
    tier0_events = [e for e in events if e.get("type") == "tier0"]
    assert len(tier0_events) == 1
    assert tier0_events[0]["ply"] == 4 and tier0_events[0]["until_ply"] == 6
    assert tier0_events[0]["ref"] == m1


def test_rev20_ensure_judgement_cites_skips_sentences_with_existing_judgement() -> None:
    game = harness.Game(GAME)
    j_subj = f"j1.{_hex24('1')}"
    j_alt = f"j2.{_hex24('2')}"
    s_ref = f"s1.{_hex24('3')}"

    # Case 1: sentence 1 already cites `j_alt`, so `j_subj` goes onto sentence 2 (keeping F3 checkable).
    out1, added1 = harness._ensure_judgement_cites(
        {
            "ply": 3,
            "sentences": [
                {"text": "대안 수는 블런더다.", "class": "sourced", "cites": [j_alt]},
                {"text": "백이 유리하다.", "class": "sourced", "cites": [s_ref]},
            ],
        },
        {3: j_subj},
        game,
    )
    assert added1 == [j_subj]
    assert out1["sentences"][0]["cites"] == [j_alt]
    assert out1["sentences"][1]["cites"] == [s_ref, j_subj]
    f3 = frames.check(
        out1,
        {
            j_alt: ("judgement", {"grade": "blunder", "label": None, "move": {"san": "c4"}}),
            j_subj: ("judgement", {"grade": "inaccuracy", "label": None, "move": {"san": "exd5"}}),
        },
        frames.FRAMES_V7,
    )
    assert f3["held"] == [] and f3["uncheckable"] == []

    # Case 2: every sentence already cites a judgement handle -> skip injection rather than corrupting F3.
    out2, added2 = harness._ensure_judgement_cites(
        {"ply": 3, "sentences": [{"text": "대안 수는 블런더다.", "class": "sourced", "cites": [j_alt]}]},
        {3: j_subj},
        game,
    )
    assert added2 == []
    assert out2["sentences"][0]["cites"] == [j_alt]

    # Case 3: explicit `judgement` proposition already cites `j_subj` -> no duplicate handle appended.
    out3, added3 = harness._ensure_judgement_cites(
        {
            "ply": 3,
            "propositions": [{"id": "pj", "kind": "judgement", "judgement": j_subj}],
            "sentences": [
                {"text": "이 수는 블런더다.", "class": "sourced", "cites": ["pj"]},
                {"text": "보충.", "class": "interpretation", "cites": [s_ref]},
            ],
        },
        {3: j_subj},
        game,
    )
    assert added3 == []
    assert out3["sentences"][1]["cites"] == [s_ref]



def test_rev20_frames_v7_dual_side_m_handles_and_distinct_segments() -> None:
    x1 = f"x1.{_hex24('a')}"
    x2 = f"x2.{_hex24('b')}"
    m_w = f"m1.{_hex24('1')}"
    m_b = f"m2.{_hex24('2')}"
    m_seg2 = f"m3.{_hex24('3')}"
    m_other = f"m4.{_hex24('4')}"
    # White goes from -4 to -1 across plies 1..2 (+3 White, -3 Black).
    book = {
        "plies": [
            {"ply": 1, "side": "white", "san": "Nxe4", "source": "agent", "standing_white": -1},
            {"ply": 2, "side": "black", "san": "Re8", "source": "agent", "standing_white": -1},
            {"ply": 3, "side": "white", "san": "Nf3", "source": "agent", "standing_white": -1},
            {"ply": 4, "side": "black", "san": "Bf8", "source": "agent", "standing_white": -1},
        ],
        "net": {"white": 3, "black": -3},
        "standing": {
            "start": {"white_minus_black": -4},
            "end": {"white_minus_black": -1, "leader_at_end": "black"},
        },
        "captured": {"by_white": [], "by_black": []},
    }
    records = {
        m_w: ("material", {"line": x1, "from": 0, "to": 2, "side": "white", "balance": 3, "ledger": book}),
        m_b: ("material", {"line": x1, "from": 0, "to": 2, "side": "black", "balance": -3, "ledger": book}),
        m_seg2: ("material", {"line": x1, "from": 0, "to": 4, "side": "white", "balance": 3, "ledger": book}),
        m_other: ("material", {"line": x2, "from": 0, "to": 2, "side": "white", "balance": 3, "ledger": book}),
    }

    for text in (
        "이 수순에서 백이 3점 앞선다.",
        "이 수순에서 흑이 3점 앞선다.",
    ):
        res = frames.check({"sentences": [{"text": text, "cites": [m_w, m_b]}]}, records, frames.FRAMES_V7)
        assert [h["rule"] for h in res["held"]] == ["F1"]
        assert res["uncheckable"] == []

    f5_res = frames.check(
        {"sentences": [{"text": "물질 변화가 없다.", "cites": [m_w, m_b]}]},
        records,
        frames.FRAMES_V7,
    )
    assert [h["rule"] for h in f5_res["held"]] == ["F5"]

    # Genuinely distinct lines or segments remain uncheckable, never collapsed.
    diff_seg = frames.check(
        {"sentences": [{"text": "이 수순에서 백이 3점 앞선다.", "cites": [m_w, m_seg2]}]},
        records,
        frames.FRAMES_V7,
    )
    diff_line = frames.check(
        {"sentences": [{"text": "이 수순에서 백이 3점 앞선다.", "cites": [m_w, m_other]}]},
        records,
        frames.FRAMES_V7,
    )
    assert [u["rule"] for u in diff_seg["uncheckable"]] == ["F1"]
    assert [u["rule"] for u in diff_line["uncheckable"]] == ["F1"]


def test_rev20_standalone_score_origin_and_citable_facts_carryover(tmp_path, monkeypatch) -> None:
    s_search = f"s4.{_hex24('4')}"
    s_analysis = f"s2.{_hex24('2')}"

    sum_search = harness._summary(
        "search_line", {"score": {"cp": 125}, "move": {"san": "Qe5"}}, {"kind": "score", "ref": s_search}
    )
    sum_analysis = harness._summary(
        "search_line",
        {"score": {"cp": -45}, "move": {"san": "exd5"}, "search": 0},
        {"kind": "score", "ref": s_analysis},
    )
    assert sum_search["source"] == "search"
    assert sum_analysis["source"] == "analysis"

    rendered_scores = harness.render_checked(
        [
            {"n": 1, "claim": {"kind": "score", "ref": s_search, "favours": "white"}, "record": sum_search},
            {"n": 2, "claim": {"kind": "score", "ref": s_analysis, "favours": "black"}, "record": sum_analysis},
        ],
        codes_only=True,
    )
    assert "탐색 루트 국면에서의 별도 탐색 백 기준 평가 +1.25(첫 응수 Qe5 기준), 백에 유리 [코드: s4]. (별도 탐색 결과이며 루트 국면 기준 평가임을 밝힐 것)" in rendered_scores
    assert "루트에서 exd5 선택 시 본 분석 백 기준 평가 -0.45, 흑에 유리 [코드: s2]." in rendered_scores
    legacy_scores = harness.render_checked(
        [{"n": 1, "claim": {"kind": "score", "ref": s_search, "favours": "white"}, "record": sum_search}],
        codes_only=False,
    )
    assert "별도 탐색" not in legacy_scores and '{"cp": 125}' in legacy_scores

    # `facts().citable` items render S3-safe summaries with exact position and carry into writer.
    from calliope.agent.sentences import Allowed, check_sentences

    b_status = f"b5.{_hex24('5')}"
    b_pawn = f"b6.{_hex24('6')}"
    citable_rendered = harness.render_checked(
        [],
        codes_only=True,
        citable_facts=[
            {
                "ref": b_status,
                "label": "status",
                "from_root": ["e2e4", "d7d5"],
                "ply": 2,
                "propositions": [
                    {"kind": "check", "checkers": []},
                    {"kind": "legal_moves", "count": 29},
                ],
            },
            {
                "ref": b_pawn,
                "label": "pawn:d5:isolated",
                "from_root": ["e2e4", "d7d5"],
                "ply": 2,
                "propositions": [{"kind": "pawn", "square": "d5", "flag": "isolated"}],
            },
        ],
        game=harness.Game(GAME),
    )
    assert "본선 ply 2(d5 후)" in citable_rendered
    assert "합법수 29개" in citable_rendered and "[인용코드: b5]" in citable_rendered
    assert "칸 d5 폰(고립 폰)" in citable_rendered and "[인용코드: b6]" in citable_rendered
    allowed_fact = Allowed()
    allowed_fact.integers.add(29)
    allowed_fact.squares.add("d5")
    assert (
        check_sentences(
            "ko",
            [{"text": "체크는 아니며 합법수 29개이고 칸 d5 폰은 고립 폰이다.", "class": "sourced", "cites": ["b5", "b6"]}],
            {"b5": allowed_fact, "b6": allowed_fact},
        )
        == []
    )

    gate = harness.Gate(None, harness.Game(GAME), None, "g")
    gate.codes_only = True
    gate._learn(
        "facts",
        {},
        json.dumps({"position": {"from_root": ["e2e4", "d7d5"], "ply": 2}, "citable": [{"label": "pawn:d5:isolated", "ref": b_pawn}]}),
    )
    assert gate.citable_facts == {
        b_pawn: {"label": "pawn:d5:isolated", "from_root": ["e2e4", "d7d5"], "ply": 2}
    }
    gate.new_moment()
    assert gate.citable_facts == {}

    # End-to-end carry-over into writer prompt when `facts().citable` has `b_pawn`.
    j3 = f"j1.{_hex24('1')}"
    monkeypatch.setattr(
        frames,
        "check",
        lambda args, records, version=None: {
            "held": [],
            "uncheckable": [],
            "ambiguous": [],
            "search_numbers": 0,
            "version": version,
        },
    )

    class _CitableServer:
        async def call_tool(self, name, arguments):
            if name == "game_overview":
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"lines": [{"ply": p, "move": f"m{p}", "grade": "blunder" if p == 3 else "best", "loss": 300 if p == 3 else 0} for p in range(1, 6)]}))],
                    isError=False,
                )
            if name == "ply":
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"judgement": j3}))],
                    isError=False,
                )
            if name == "facts":
                return SimpleNamespace(
                    content=[
                        SimpleNamespace(
                            type="text",
                            text=json.dumps(
                                {
                                    "position": {"from_root": ["e2e4", "d7d5"], "ply": 2},
                                    "citable": [{"label": "pawn:d5:isolated", "ref": b_pawn}],
                                }
                            ),
                        )
                    ],
                    isError=False,
                )
            if name == "detail":
                ref = arguments["ref"]
                if ref == s_search:
                    return SimpleNamespace(
                        content=[SimpleNamespace(type="text", text=json.dumps({"kind": "search_line", "item": {"score": {"cp": 125}, "move": {"san": "Qe5"}}}))],
                        isError=False,
                    )
                if ref == b_pawn:
                    return SimpleNamespace(
                        content=[SimpleNamespace(type="text", text=json.dumps({"kind": "board_item", "item": {"label": "pawn:d5:isolated", "propositions": [{"kind": "pawn", "square": "d5", "flag": "isolated"}]}}))],
                        isError=False,
                    )
            if name == "submit_commentary":
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps({"accepted": True}))],
                    isError=False,
                )
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")], isError=False)

    monkeypatch.setattr(harness, "check_claim", lambda claim, kind, item: ("agrees", {"score": {"cp": 125}, "move": "Qe5", "source": "search"}))
    claims_json = json.dumps({"claims": [{"kind": "score", "ref": s_search, "favours": "white"}]})
    agent = _Model(
        [
            _reply(calls=[("facts", {"game": "g", "ply": 2})]),
            _reply(f"FACTS\n```json\n{claims_json}\n```"),
            _reply(calls=[("submit_commentary", {"ply": 3, "sentences": [{"text": "d5 폰은 고립 폰이다.", "class": "sourced", "cites": [j3, "b6", s_search]}]})]),
            _reply("done"),
        ]
    )
    spec = rx_run.RunSpec(
        arm="H",
        set_name="validation",
        game="g",
        pgn=GAME,
        moments=[3],
        base=tmp_path,
        records=tmp_path,
        work=tmp_path,
        game_id="g",
        harness_revision=20,
    )
    log = rx_run.AgentLog(tmp_path / "RUN_CIT" / "agent.jsonl", "RUN_CIT")
    totals = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0}
    reason = anyio.run(
        harness.harness_loop,
        _CitableServer(),
        agent,
        [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "TASK"}],
        [{"type": "function", "function": {"name": n, "parameters": {"properties": {}}}} for n in ("ply", "facts", "detail", "submit_commentary")],
        spec,
        log,
        totals,
        rx_run._loop,
        _Model([_reply(json.dumps({"pass": True, "problems": []}))]),
        [(3, "2.exd5")],
    )
    log.close()
    assert reason == "done"
    writer_msg = agent.requests[2][-1]["content"]
    assert "별도 탐색 백 기준 평가 +1.25(첫 응수 Qe5 기준)" in writer_msg
    assert "칸 d5 폰(고립 폰)" in writer_msg and "본선 ply 2(d5 후)" in writer_msg and "[인용코드: b6]" in writer_msg


def test_rev20_round7_root_scores_variation_labels_and_refused_cap() -> None:
    game = harness.Game(GAME)
    gate = harness.Gate(None, game, None, "g")
    gate.codes_only = True
    gate.tier2_lean = True
    gate.phase = "facts"
    gate.current_ply = 3
    gate.messages = harness.ALL_MESSAGES[20]

    # 1. `explore` and `compare_lines` record the exact root position evaluated by each search `s...`.
    s_explore = f"s3.{_hex24('3')}"
    s_rank = f"s5.{_hex24('5')}"
    s_end = f"s6.{_hex24('6')}"
    gate._learn(
        "explore",
        {},
        json.dumps(
            {
                "ref": f"x1.{_hex24('a')}",
                "search": {
                    "position": {"from_root": ["e2e4"]},
                    "lines": [{"ref": s_explore, "score": {"cp": 25}, "move": {"san": "c5"}}],
                },
            }
        ),
    )
    gate._learn(
        "compare_lines",
        {},
        json.dumps(
            {
                "from": {"ply": 2},
                "ranking": {
                    "source": "search",
                    "moves": [{"move": "2.Nc3", "uci": "b1c3", "source": "search", "score_ref": s_rank}],
                },
                "lines": {
                    "played": {
                        "ref": f"x2.{_hex24('b')}",
                        "moves": ["exd5", "Nxd5"],
                        "end": {"source": "search", "end_score_at": 1, "score_ref": s_end},
                    },
                    "candidates": [],
                },
            }
        ),
    )
    assert gate.score_roots[s_explore] == ["e2e4"]
    assert gate.score_roots[s_rank] == ["e2e4", "d7d5", "b1c3"]
    assert gate.score_roots[s_end] == ["e2e4", "d7d5", "e4d5"]

    rendered = harness.render_checked(
        [
            {
                "n": 1,
                "claim": {"kind": "score", "ref": s_explore, "favours": "white"},
                "record": {"score": {"cp": 25}, "move": "c5", "source": "search"},
            }
        ],
        codes_only=True,
        score_roots=gate.score_roots,
        game=game,
    )
    assert "c5 뒤" not in rendered
    assert "본선 ply 1(e4 후)에서의 별도 탐색 백 기준 평가 +0.25(첫 응수 c5 기준)" in rendered
    assert "루트 국면 기준 평가임을 밝힐 것" in rendered

    # 2. Equal-length variations carry distinct `from_root` tags on `facts().citable`.
    b_var_a = f"b7.{_hex24('7')}"
    b_var_b = f"b8.{_hex24('8')}"
    gate._learn(
        "facts",
        {},
        json.dumps(
            {
                "position": {"from_root": ["e2e4", "d7d5", "b1c3", "g8f6"], "ply": 4},
                "citable": [{"label": "status", "ref": b_var_a}],
            }
        ),
    )
    gate._learn(
        "facts",
        {},
        json.dumps(
            {
                "position": {"from_root": ["e2e4", "d7d5", "e4d5", "d8d5"], "ply": 4},
                "citable": [{"label": "status", "ref": b_var_b}],
            }
        ),
    )
    var_rendered = harness.render_checked(
        [],
        codes_only=True,
        citable_facts=[
            {"ref": b_var_a, **gate.citable_facts[b_var_a], "propositions": [{"kind": "check", "checkers": []}, {"kind": "legal_moves", "count": 30}]},
            {"ref": b_var_b, **gate.citable_facts[b_var_b], "propositions": [{"kind": "check", "checkers": []}, {"kind": "legal_moves", "count": 28}]},
        ],
        game=game,
    )
    assert "변화선(ply 2→4: 2.Nc3 2...Nf6)" in var_rendered
    assert "변화선(ply 3→4: 2...Qxd5)" in var_rendered

    # 3. Over-cap refused `facts` call never populates `citable_facts`, `ref_positions`, or `moment_names`.
    class _Logged:
        def __init__(self):
            self.events = []

        def write(self, event):
            self.events.append(event)

    b_refused = f"b9.{_hex24('9')}"
    f_refused = f"f9.{_hex24('a')}"
    oversized_payload = json.dumps(
        {
            "position": {"from_root": ["e2e4"], "ply": 1},
            "families": {"pieces": {"ref": f_refused}},
            "citable": [{"label": "status", "ref": b_refused}],
            "padding": "x" * 200,
        }
    )

    class _OversizedServer:
        async def call_tool(self, name, arguments):
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=oversized_payload)],
                isError=False,
            )

    clean_log = _Logged()
    gated = harness.Gate(_OversizedServer(), game, clean_log, "g")
    gated.codes_only = True
    gated.tier2_lean = True
    gated.phase = "facts"
    gated.current_ply = 3
    gated.messages = harness.ALL_MESSAGES[20]
    gated.cap = 100
    ans = anyio.run(gated.call_tool, "facts", {"game": "g", "ply": 1})
    assert ans.isError is True
    assert any(e.get("type") == "tool_refused" for e in clean_log.events)
    assert gated.citable_facts == {}
    assert gated.ref_positions == {}
    assert gated.moment_names == {}




def test_rev20_round8_provenance_forged_ledger_and_handle_budget_safety(tmp_path) -> None:
    from calliope.agent import Limits

    # 1. `Gate._learn` marks conflicting `m` codes for one `x` handle as ambiguous.
    gate = harness.Gate(None, harness.Game(GAME), None, "g")
    gate.codes_only = True
    x_shared = f"x1.{_hex24('a')}"
    m_a = f"m1.{_hex24('1')}"
    m_b = f"m2.{_hex24('2')}"
    gate._learn("explore", {}, json.dumps({"ref": x_shared, "ledger": {"ref": m_a}}))
    assert gate.line_materials[x_shared] == m_a
    gate._learn("explore", {}, json.dumps({"ref": x_shared, "ledger": {"ref": m_b}}))
    assert x_shared not in gate.line_materials and x_shared in gate.line_materials_ambiguous
    gate.new_moment()
    assert gate.line_materials_ambiguous == set()

    # 2. `frames.check` ignores forged client-submitted `_ledger` / `_handle` on explicit props.
    real_book = {
        "plies": [
            {"ply": 1, "side": "white", "san": "Nxe4", "source": "agent", "standing_white": -1},
        ],
        "net": {"white": 3, "black": -3},
        "standing": {"start": {"white_minus_black": -4}, "end": {"white_minus_black": -1}},
        "captured": {"by_white": [], "by_black": []},
    }
    forged_book = {
        "plies": [
            {"ply": 1, "side": "white", "san": "Nxe4", "source": "search", "standing_white": 3},
        ],
        "net": {"white": 3, "black": -3},
        "standing": {"start": {"white_minus_black": 0}, "end": {"white_minus_black": 3}},
        "captured": {"by_white": [], "by_black": []},
    }
    sub_forged = {
        "propositions": [
            {
                "id": "p1",
                "kind": "material",
                "line": x_shared,
                "from": 0,
                "to": 1,
                "side": "white",
                "balance": 3,
                "_ledger": forged_book,
                "_handle": m_a,
            }
        ],
        "sentences": [{"text": "이 수순에서 백이 3점 앞선다.", "cites": ["p1"]}],
    }
    for ver in (frames.FRAMES_V6, frames.FRAMES_V7):
        res = frames.check(sub_forged, {x_shared: ("explored_line", {"ledger": real_book})}, ver)
        assert [h["rule"] for h in res["held"]] == ["F1"]
        assert res["search_numbers"] == 0

    # 3. Tight `max_handles` allows regular `f`/`x` calls and cleanly omits auxiliary `b`/`m`.
    probe = session(tmp_path / "probe")
    try:
        g_probe = probe.open_game(pgn=GAME, plies="1-3")["game"]
        used_before = len(probe.handles)
        # Need 2 slots for `facts(families=["status", "pawns"])` regular `f` handles, no room for `b`.
        f_ans_probe = probe.facts(g_probe, {"ply": 2, "at": "after"}, families=["status", "pawns"])
        assert f_ans_probe.get("citable")
    finally:
        probe.close()

    tight = session(tmp_path / "tight", limits=Limits(max_handles=used_before + 2))
    try:
        g_tight = tight.open_game(pgn=GAME, plies="1-3")["game"]
        assert len(tight.handles) == used_before

        # `facts()` gets both regular `f` handles and omits auxiliary `citable` `b` handles.
        f_tight = tight.facts(g_tight, {"ply": 2, "at": "after"}, families=["status", "pawns"])
        assert set(f_tight["families"]) == {"status", "pawns"}
        assert "citable" not in f_tight
        assert len(tight.handles) == used_before + 2

        # Allow 1 more handle (`x` from `explore`), not enough for 2 `m` handles: omits `ledger.ref`.
        tight.limits = Limits(max_handles=len(tight.handles) + 1)
        ex_tight = tight.explore(g_tight, {"ply": 2, "at": "after"}, ["exd5"])
        assert ex_tight["ref"].startswith("x")
        assert "ref" not in ex_tight["ledger"] and "side_refs" not in ex_tight["ledger"]

        # Room for `squares()`'s 2 regular `f` handles (`pieces`, `exchange`), zero for auxiliary `b`.
        used_sq = len(tight.handles)
        tight.limits = Limits(max_handles=used_sq + 2)
        sq_tight = tight.squares(g_tight, {"ply": 2, "at": "after"}, ["d5"])
        assert set(sq_tight["refs"]) == {"pieces", "exchange"}
        assert sq_tight["squares"] and "ref" not in sq_tight["squares"][0]
        assert len(tight.handles) == used_sq + 2
    finally:
        tight.close()


def test_rev21_is_rev20_with_harness_guide_v5() -> None:
    """Change log 2026-12-04: rev. 21 is rev. 20 with `harness_guide_v5` — v4 with guide v9's
    additions (citing per sentence, a refusal met by citing first, the opening without uncited
    moves) and S3's ranks, mate counts and signed mates. Every other line is v4's."""

    from pathlib import Path

    info21 = rx_run._harness_info(
        SimpleNamespace(arm="H", harness_revision=21, harness_guide=None)
    )
    info20 = rx_run._harness_info(
        SimpleNamespace(arm="H", harness_revision=20, harness_guide=None)
    )
    assert info21["harness_guide"] == "harness_guide_v5"
    assert {k: v for k, v in info21.items() if k != "harness_guide"} == {
        k: v for k, v in info20.items() if k != "harness_guide"
    }
    prompts = Path(harness.__file__).parent / "prompts"
    v4 = (prompts / "harness_guide_v4.md").read_text(encoding="utf-8")
    v5 = (prompts / "harness_guide_v5.md").read_text(encoding="utf-8")
    for added in ("인용은 문장마다 검사합니다", "먼저 그 값을 가진 근거 코드를", "`-M3`",
                  "그 라인의 `s…`를", "기보 없이 말로 씁니다"):  # fmt: skip
        assert added in v5 and added not in v4, added
    changed = set(v4.splitlines()[1:]) - set(v5.splitlines())
    assert len(changed) == 3, changed
