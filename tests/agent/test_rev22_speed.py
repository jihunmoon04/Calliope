"""Harness rev. 22: tier 2's facts stages at once, the writers in order, no closing answer after an
accepted tier-2 submission, and tier 1's digests fetched while tier 2 writes (change log
2026-12-05). The records still pair with the server's calls in order (`check.asked_calls`)."""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import anyio
from agent_helpers import GAME

from tools.rx import check, frames, harness
from tools.rx import model as rx_model
from tools.rx import run as rx_run
from tools.rx.turns import Ordered, TurnLock, held
from tools.serve.commentary import ProgressLog

MOMENTS = [(3, "2.exd5"), (4, "2...Nf6"), (6, "3...Nxd5")]
B = "b3." + "4" * 24
STORY = "[지금까지의 해설]"


def _reply(content=None, calls=()):
    msg = {"content": content}
    if calls:
        msg["tool_calls"] = [
            {"id": f"c{time.monotonic_ns()}-{i}", "type": "function",
             "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)
        ]  # fmt: skip
    return rx_model.Reply(
        message=msg, usage={"input_tokens": 10, "output_tokens": 5, "cost": 0.001}, body_fields=[]
    )


def _text(value) -> SimpleNamespace:
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(value))],
                           isError=False)  # fmt: skip


class _Server:
    """The MCP server's answers; one call at a time, as the real one (AG-D C9)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.submits: list[dict] = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        await anyio.sleep(0.01)
        if name == "game_overview":
            lines = [{"ply": p, "move": f"m{p}", "grade": "best", "loss": 0} for p in range(1, 11)]
            lines[7] = {"ply": 8, "move": "4...e6", "grade": "inaccuracy", "loss": 80}
            return _text({"lines": lines})
        if name == "ply":
            return _text({"judgement": "j1." + "1" * 24})
        if name == "detail":
            item = {"square": "d5", "piece": "black pawn on d5",
                    "entry": {"square": "d5", "piece": "black pawn on d5",
                              "attackers": [{"piece": "Pe4"}], "defenders": []}}  # fmt: skip
            return _text({"kind": "board_item", "item": item})
        if name == "submit_commentary":
            self.submits.append(arguments)
            if "items" in arguments:
                return _text({"items": [{"index": i, "outcome": "accepted"}
                                        for i in range(len(arguments["items"]))]})  # fmt: skip
            return _text({"accepted": True})
        return _text({})


class _Agent:
    """Answers by what it is asked: a moment's facts, its writer, or a tier-1 batch. Each request
    takes a while, so concurrent moments overlap."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.active = 0
        self.most = 0
        self.requests: list[tuple[str, int | None, list[dict]]] = []

    def count(self, messages, tools, tool_choice=None):
        return 500

    def complete(self, messages, tools, tool_choice=None):
        kind, ply = self._kind(messages)
        with self.lock:
            self.active += 1
            self.most = max(self.most, self.active)
            self.requests.append((kind, ply, json.loads(json.dumps(messages))))
        try:
            time.sleep(0.15)
        finally:
            with self.lock:
                self.active -= 1
        if kind == "facts":
            claims = {"claims": [{"kind": "defenders", "ref": B, "square": "d5", "value": []}]}
            return _reply(f"FACTS {ply}\n```json\n{json.dumps(claims)}\n```")
        if kind == "writer" and messages[-1].get("role") == "tool":
            return _reply("제출했다.")  # rev. 21's closing answer
        if kind == "writer":
            text = f"장면 {ply}의 해설."
            return _reply(calls=[("submit_commentary", {"ply": ply, "sentences": [
                {"text": text, "class": "sourced", "cites": [B]}]})])  # fmt: skip
        if kind == "tier1":
            return _reply(calls=[("submit_commentary", {"items": [
                {"ply": 8, "sentences": [{"text": "8수는 부정확.", "class": "sourced",
                                          "cites": [B]}]}]})])  # fmt: skip
        return _reply("done")

    @staticmethod
    def _kind(messages) -> tuple[str, int | None]:
        if messages[0]["content"] != "SYSTEM":
            return "tier1", None
        users = [m for m in messages if m.get("role") == "user"]
        for ply, move in MOMENTS:
            if any(f"[{move} — 쓰기]" in (m.get("content") or "") for m in users):
                return "writer", ply
        for ply, move in MOMENTS:
            if any(f"[{move} — 사실과 결정적 원인]" in (m.get("content") or "") for m in users):
                return "facts", ply
        return "other", None


class _Judge:
    def complete(self, messages, tools=None, tool_choice=None):
        return _reply(json.dumps({"pass": True, "problems": []}))


def _run(tmp_path, monkeypatch, revision: int):
    monkeypatch.setattr(frames, "check", lambda args, records, version=None: {
        "held": [], "uncheckable": [], "ambiguous": [], "search_numbers": 0, "version": version})  # fmt: skip
    spec = rx_run.RunSpec(arm="H", set_name="validation", game="g", pgn=GAME,
                          moments=[p for p, _ in MOMENTS], base=tmp_path, records=tmp_path,
                          work=tmp_path, game_id="g", harness_revision=revision)  # fmt: skip
    log = rx_run.AgentLog(tmp_path / f"R{revision}" / "agent.jsonl", f"R{revision}")
    server, agent = _Server(), _Agent()
    totals = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0}
    tools = [{"type": "function", "function": {"name": n, "parameters": {"properties": {}}}}
             for n in ("ply", "detail", "submit_commentary")]  # fmt: skip
    started = time.monotonic()
    reason = anyio.run(harness.harness_loop, server, agent,
                       [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "T"}],
                       tools, spec, log, totals, rx_run._loop, _Judge(), MOMENTS)  # fmt: skip
    elapsed = time.monotonic() - started
    log.close()
    lines = check.lines(tmp_path / f"R{revision}" / "agent.jsonl")
    return reason, server, agent, lines, elapsed


def test_rev22_runs_the_facts_at_once_and_the_writers_in_order(tmp_path, monkeypatch) -> None:
    reason, server, agent, lines, _ = _run(tmp_path, monkeypatch, 22)
    assert reason == "done"
    assert agent.most >= 2  # the facts stages overlapped
    writers = [(ply, msgs) for kind, ply, msgs in agent.requests if kind == "writer"]
    assert [ply for ply, _ in writers] == [3, 4, 6]  # one at a time, in the moments' order
    texts = [" ".join(m.get("content") or "" for m in msgs if m.get("role") == "user")
             for _, msgs in writers]  # fmt: skip
    assert STORY not in texts[0]  # nothing accepted before the first moment
    assert STORY in texts[1] and "장면 3의 해설." in texts[1]
    assert "장면 3의 해설." in texts[2] and "장면 4의 해설." in texts[2]
    facts = [msgs for kind, _, msgs in agent.requests if kind == "facts"]
    assert facts and all(STORY not in json.dumps(m, ensure_ascii=False) for m in facts)
    # no closing answer after an accepted tier-2 submission: one facts and one writer request each
    for ply, _ in MOMENTS:
        assert [k for k, p, _ in agent.requests if p == ply] == ["facts", "writer"]
    tier2 = [s for s in server.submits if "items" not in s]
    assert sorted(s["ply"] for s in tier2) == [3, 4, 6]
    # tier 1's digest of ply 8 was fetched before tier 1 began, and once
    assert [a.get("ply") for n, a in server.calls if n == "ply"].count(8) == 1
    seq_plan = next(x["seq"] for x in lines if x["type"] == "tiers_plan")
    seq_ply8 = next(x["seq"] for x in lines if x["type"] == "harness_call"
                    and x.get("tool") == "ply" and x.get("ply") == 8)  # fmt: skip
    assert seq_ply8 < seq_plan
    assert any(s.get("items") for s in server.submits)  # tier 1 still ran
    # the record pairs with the server's calls in order (the run checker)
    assert [name for _, name, _ in check.asked_calls(lines)] == [n for n, _ in server.calls]
    ends = [x for x in lines if x["type"] == "harness" and x.get("stage") == "moment_end"]
    assert sorted(x["ply"] for x in ends) == [3, 4, 6]
    assert all(x["reason"] == "submitted" for x in ends)


def test_rev21_stays_serial_with_its_closing_answer(tmp_path, monkeypatch) -> None:
    reason, server, agent, lines, _ = _run(tmp_path, monkeypatch, 21)
    assert reason == "done"
    assert agent.most == 1
    # rev. 21 asks once more after the accepted submission, and fetches tier 1's digests later
    for ply, _ in MOMENTS:
        assert [k for k, p, _ in agent.requests if p == ply] == ["facts", "writer", "writer"]
    seq_plan = next(x["seq"] for x in lines if x["type"] == "tiers_plan")
    seq_ply8 = next(x["seq"] for x in lines if x["type"] == "harness_call"
                    and x.get("tool") == "ply" and x.get("ply") == 8)  # fmt: skip
    assert seq_ply8 > seq_plan
    assert [name for _, name, _ in check.asked_calls(lines)] == [n for n, _ in server.calls]


def test_rev22_is_rev21_otherwise() -> None:
    for table in (harness.VERSIONS, harness.FRAMES, harness.TIER1_GUIDES, harness.GUIDES):
        assert table[22] == table[21]
    for group in (harness.PER_MOMENT, harness.TIERED, harness.LEAN_TIER1, harness.SHORT_HANDLES,
                  harness.COMPLETE_CITES, harness.REVIEWED, harness.TIER2_LEAN, harness.WRITER,
                  harness.STANDING_NUMBERS, harness.CODES_ONLY):  # fmt: skip
        assert 21 in group and 22 in group
    assert 21 not in harness.CONCURRENT and 22 in harness.CONCURRENT


def test_the_turn_lock_is_reentrant_and_orders_calls() -> None:
    order: list[str] = []

    class Slow:
        async def call_tool(self, name, arguments=None):
            order.append(f"start {name}")
            await anyio.sleep(0.02)
            order.append(f"end {name}")
            return name

    async def main():
        lock = TurnLock()
        session = Ordered(Slow(), lock)
        owner = SimpleNamespace(turn_lock=lock)

        async def turn():
            async with held(owner):  # a turn holds the lock across its calls
                await session.call_tool("a")  # re-entrant: does not wait for itself
                await session.call_tool("b")

        async with anyio.create_task_group() as group:
            group.start_soon(turn)
            await anyio.sleep(0.005)
            group.start_soon(session.call_tool, "c")  # waits for the turn

    anyio.run(main)
    assert order == ["start a", "end a", "start b", "end b", "start c", "end c"]


def test_held_without_a_lock_does_nothing() -> None:
    async def main():
        async with held(SimpleNamespace()):
            return True

    assert anyio.run(main)


def test_progress_follows_concurrent_moments_and_the_writer() -> None:
    snaps: list[dict] = []
    progress = ProgressLog({"cost": 0.0}, snaps.append, tier2_total=3)
    for ply in (3, 4, 6):
        progress.write({"type": "moment_start", "ply": ply})
    assert progress.state["tier2_running"] == 3 and progress.state["current_ply"] == 6
    progress.write({"type": "writer_start", "ply": 3})
    assert progress.state["current_ply"] == 3
    progress.write({"type": "harness", "stage": "moment_end", "ply": 3, "reason": "submitted"})
    assert progress.state["tier2_running"] == 2 and progress.state["current_ply"] == 4
    assert progress.state["tier2_done"] == 1 and progress.state["accepted"] == 1
    progress.write({"type": "writer_start", "ply": 4})
    # a submission without `items` is the writer's moment's
    progress.record_submit({"ply": 4, "sentences": []}, json.dumps({"accepted": True}),
                           harness.Game(GAME))  # fmt: skip
    assert 4 in progress.accepted_plies


def test_rev23_is_rev22_with_guide_v6_and_no_tier2_overview(tmp_path, monkeypatch) -> None:
    """Change log 2026-12-05: guide v6 names `facts`' families; tier 2 is not offered
    `game_overview`. Everything else is rev. 22's."""

    for table in (harness.VERSIONS, harness.FRAMES, harness.TIER1_GUIDES):
        assert table[23] == table[22]
    for group in (harness.PER_MOMENT, harness.TIERED, harness.LEAN_TIER1, harness.SHORT_HANDLES,
                  harness.COMPLETE_CITES, harness.REVIEWED, harness.TIER2_LEAN, harness.WRITER,
                  harness.STANDING_NUMBERS, harness.CODES_ONLY, harness.CONCURRENT):  # fmt: skip
        assert 22 in group and 23 in group
    assert 23 in harness.NO_OVERVIEW and 22 not in harness.NO_OVERVIEW
    assert harness.guide_of(23) == "harness_guide_v6" and harness.guide_of(22) == "harness_guide_v5"
    v5 = (harness.PROMPTS / "harness_guide_v5.md").read_text(encoding="utf-8").splitlines()
    v6 = (harness.PROMPTS / "harness_guide_v6.md").read_text(encoding="utf-8").splitlines()
    changed = [(a, b) for a, b in zip(v5, v6, strict=True) if a != b]
    assert len(changed) == 2  # the title and the `facts` line
    facts = changed[1][1]
    for family in ("status", "pieces", "exchange", "pawns", "patterns"):
        assert f"`{family}`" in facts
    assert "family 이름이 아닙니다" in facts

    offered: list[list[str]] = []
    agent = _Agent()
    complete = agent.complete

    def recording(messages, tools, tool_choice=None):
        offered.append([t["function"]["name"] for t in tools])
        return complete(messages, tools, tool_choice)

    agent.complete = recording
    monkeypatch.setattr(frames, "check", lambda args, records, version=None: {
        "held": [], "uncheckable": [], "ambiguous": [], "search_numbers": 0, "version": version})  # fmt: skip
    for revision in (22, 23):
        offered.clear()
        spec = rx_run.RunSpec(arm="H", set_name="validation", game="g", pgn=GAME,
                              moments=[p for p, _ in MOMENTS], base=tmp_path, records=tmp_path,
                              work=tmp_path, game_id="g", harness_revision=revision)  # fmt: skip
        log = rx_run.AgentLog(tmp_path / f"O{revision}" / "agent.jsonl", f"O{revision}")
        totals = {"turns": 0, "tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0}
        tools = [{"type": "function", "function": {"name": n, "parameters": {"properties": {}}}}
                 for n in ("ply", "game_overview", "detail", "submit_commentary")]  # fmt: skip
        reason = anyio.run(harness.harness_loop, _Server(), agent,
                           [{"role": "system", "content": "SYSTEM"},
                            {"role": "user", "content": "T"}],
                           tools, spec, log, totals, rx_run._loop, _Judge(), MOMENTS)  # fmt: skip
        log.close()
        assert reason == "done"
        facts_offers = [names for names in offered if "ply" in names]
        assert facts_offers
        assert all(("game_overview" in names) is (revision == 22) for names in facts_offers)


def test_rev24_is_rev23_with_sentences_marked_fact_or_inference() -> None:
    """Change log 2026-12-05: rev. 24 asks each sourced sentence for `kind` — a fact one source
    states, or an inference tying cited facts together — and the deciding inference first."""

    for group in (harness.PER_MOMENT, harness.TIERED, harness.LEAN_TIER1, harness.SHORT_HANDLES,
                  harness.COMPLETE_CITES, harness.REVIEWED, harness.TIER2_LEAN, harness.WRITER,
                  harness.STANDING_NUMBERS, harness.CODES_ONLY, harness.CONCURRENT, harness.NO_OVERVIEW):  # fmt: skip
        assert 23 in group and 24 in group
    assert harness.FRAMES[24] == harness.FRAMES[23] and harness.KINDS == (24,)
    assert harness.VERSIONS[24] == ("harness_v9", "harness_judge_v3", None)
    assert harness.guide_of(24) == "harness_guide_v7" and harness.TIER1_GUIDES[24] == "harness_tier1_v6"
    texts = harness.ALL_MESSAGES[24]
    for key in ("write", "submit"):
        assert "추론(`inference`)" in texts[key]
    assert '"kind": "fact" | "inference"' in texts["write"] and '"kind": "fact"|"inference"' in texts["tier1_task"]
    for name in ("harness_guide_v7", "harness_tier1_v6"):
        guide = (harness.PROMPTS / f"{name}.md").read_text(encoding="utf-8")
        assert '`kind: "fact"`' in guide and '`kind: "inference"`' in guide

    tools = [{"type": "function", "function": {"name": "submit_commentary", "parameters": {}}}]
    for tier in (1, 2):
        marked = json.dumps(harness._codes_only_tools(tools, tier=tier, kinds=True))
        plain = json.dumps(harness._codes_only_tools(tools, tier=tier))
        assert '"kind"' in marked and '"inference"' in marked and '"kind"' not in plain
