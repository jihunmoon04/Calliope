"""PX-D P2 (§5): the positional cards' route, its jobs, and their start beside the AI commentary."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from helpers import RATED, slot
from test_jobs import accept, stub
from test_web import call

from calliope.server.jobs import Jobs
from calliope.server.web import serve
from tools.positional.writer import GUIDE
from tools.serve.commentary import CommentaryConfig, CommentaryJobs
from tools.serve.positional import PositionalJobs

VIEWER = Path(__file__).resolve().parents[2] / "viewer"
JSON = {"Content-Type": "application/json"}


def _cards(model: str) -> dict:
    return {"format": "calliope_positional_v1", "version": 1, "state": "done",
            "identity": {"index": None, "guide": GUIDE, "model": model},
            "cards": [{"ply": 3, "text": "비슷한 대국에서는 …", "cites": ["R1"], "references": []}]}  # fmt: skip


class _Writer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def __call__(self, game_dir: Path, model: str) -> dict:
        self.calls.append((game_dir.name, model))
        return _cards(model)


def _serve(tmp_path: Path, pjobs=None, cjobs=None):
    table = Jobs(tmp_path, slot()[0], analyse=stub, queue_limit=3, check=accept)
    table.recover()
    server = serve(table, VIEWER, port=0, commentary_jobs=cjobs)
    server.positional_jobs = pjobs
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return table, server, server.server_address[1]


def test_positional_jobs_write_once_and_again_when_forced(tmp_path: Path) -> None:
    writer = _Writer()
    pjobs = PositionalJobs(tmp_path, None, "claude-haiku-5-5", writer=writer)
    (tmp_path / "games" / "g1").mkdir(parents=True)
    assert pjobs.status("g1")["state"] == "none"
    status, active = pjobs.start("g1")
    assert status["state"] == "queued" and not active and pjobs.active()
    assert pjobs.start("g1")[1]  # queued already
    assert pjobs.run_next() and not pjobs.active()
    status = pjobs.status("g1")
    assert status["state"] == "done" and status["cards"][0]["ply"] == 3 and status["model"] == "claude-haiku-5-5"
    assert pjobs.start("g1")[0]["state"] == "done" and not pjobs.queue  # current: not written again
    assert pjobs.start("g1", "claude-sonnet-5-5")[0]["state"] == "queued"  # another model
    pjobs.run_next()
    assert pjobs.start("g1", "claude-sonnet-5-5", force=True)[0]["state"] == "queued"
    assert writer.calls == [("g1", "claude-haiku-5-5"), ("g1", "claude-sonnet-5-5")]


def test_a_failed_run_is_told_and_leaves_no_cards(tmp_path: Path) -> None:
    def broken(game_dir, model):
        raise OSError("no index")

    pjobs = PositionalJobs(tmp_path, None, "claude-haiku-5-5", writer=broken)
    (tmp_path / "games" / "g1").mkdir(parents=True)
    pjobs.start("g1")
    pjobs.run_next()
    status = pjobs.status("g1")
    assert status["state"] == "failed" and "no index" in status["error"] and status["cards"] == []


def test_without_an_index_the_jobs_are_off(tmp_path: Path) -> None:
    pjobs = PositionalJobs(tmp_path, None, "claude-haiku-5-5", index=tmp_path / "missing.sqlite")
    assert not pjobs.enabled and "색인" in pjobs.capabilities()["reason"]


def test_the_route_serves_kept_cards_without_a_runner(tmp_path: Path) -> None:
    table, server, port = _serve(tmp_path)
    try:
        assert call(port, "GET", f"/api/games/{'a' * 64}/positional")[0] == 404
        job, _ = table.submit(RATED, "1-4")
        jid = job["id"]
        body = json.loads(call(port, "GET", f"/api/games/{jid}/positional")[2])
        assert body == {"available": False, "reason": body["reason"], "state": "none", "cards": []}
        (tmp_path / "games" / jid / "positional.json").write_text(json.dumps(_cards("m")), encoding="utf-8")
        body = json.loads(call(port, "GET", f"/api/games/{jid}/positional")[2])
        assert body["state"] == "done" and body["cards"][0]["text"].startswith("비슷한")
        table.run_next()
        code, _, body = call(port, "POST", f"/api/games/{jid}/positional", b"{}", JSON)
        assert code == 503
    finally:
        server.shutdown()
        server.server_close()


def test_the_cards_start_with_the_commentary_on_its_model(tmp_path: Path) -> None:
    release = threading.Event()

    def runner(pgn, data_dir, stockfish, config, *, ply_range, cancel_event, on_update):
        release.wait(timeout=5)
        return {"reason": "done", "totals": {"cost": 0.0}, "accepted": 0}

    config = CommentaryConfig(enabled=True, model="claude-haiku-5-5", extra_models=("claude-sonnet-5-5",))
    cjobs = CommentaryJobs(tmp_path, "stockfish", config, runner=runner, queue_limit=2)
    writer = _Writer()
    pjobs = PositionalJobs(tmp_path, None, "claude-haiku-5-5", writer=writer)
    table, server, port = _serve(tmp_path, pjobs, cjobs)
    try:
        job, _ = table.submit(RATED, "1-4")
        jid = job["id"]
        # not analysed yet: neither starts
        assert call(port, "POST", f"/api/games/{jid}/positional", b"{}", JSON)[0] == 409
        table.run_next()
        assert call(port, "POST", f"/api/games/{jid}/positional", b'{"force": 1}', JSON)[0] == 400
        code, _, _ = call(port, "POST", f"/api/games/{jid}/commentary", b'{"model": "claude-sonnet-5-5"}', JSON)
        assert code == 202
        body = json.loads(call(port, "GET", f"/api/games/{jid}/positional")[2])
        assert body["state"] == "queued" and body["model"] == "claude-sonnet-5-5"
        assert server.busy()
        pjobs.run_next()
        body = json.loads(call(port, "GET", f"/api/games/{jid}/positional")[2])
        assert body["state"] == "done" and body["cards"] and writer.calls == [(jid, "claude-sonnet-5-5")]
        code, _, body = call(port, "POST", f"/api/games/{jid}/positional", b'{"force": true}', JSON)
        assert code == 202 and json.loads(body)["state"] == "queued"
    finally:
        release.set()
        server.shutdown()
        server.server_close()
