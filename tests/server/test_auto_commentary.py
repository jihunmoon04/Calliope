"""UX-4: a game posted with `commentary: true` gets its AI commentary as soon as its analysis is
done. The result page does not wait for it; a game that already has a current commentary is not
written again; without a generator the request says so."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from helpers import RATED, slot
from test_jobs import accept, stub
from test_web import call

from calliope.server.jobs import Jobs
from calliope.server.web import serve
from tools.serve.commentary import CommentaryConfig, CommentaryJobs

JSON = {"Content-Type": "application/json"}


def _server(tmp_path: Path, commentary_jobs):
    table = Jobs(tmp_path, slot()[0], analyse=stub, queue_limit=3, check=accept)
    table.recover()
    server = serve(table, Path(__file__).resolve().parents[2] / "viewer", port=0,
                   commentary_jobs=commentary_jobs)  # fmt: skip
    table.on_done = server.analysis_done  # as tools.serve wires it
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return table, server, server.server_address[1]


def _generator(tmp_path: Path, started: list[str]):
    def runner(pgn, data_dir, stockfish, config, *, ply_range, cancel_event, on_update):
        started.append(pgn)
        return {"reason": "done", "totals": {"cost": 0.0}, "accepted": 0}

    config = CommentaryConfig(enabled=True, model="claude-haiku-5-5", cost_limit=1.0)
    return CommentaryJobs(tmp_path, "stockfish", config, runner=runner)


def _post(port: int, payload: dict) -> tuple[int, dict]:
    code, _, body = call(port, "POST", "/api/games", json.dumps(payload).encode(), JSON)
    return code, json.loads(body)


def test_the_commentary_starts_when_the_analysis_ends(tmp_path: Path) -> None:
    started: list[str] = []
    cjobs = _generator(tmp_path, started)
    table, server, port = _server(tmp_path, cjobs)
    try:
        code, body = _post(port, {"pgn": RATED, "plies": "1-4", "commentary": True})
        assert code == 202 and body["commentary"] == "after_analysis"
        jid = body["id"]
        assert cjobs.status(jid)["state"] == "idle"  # nothing before the analysis
        table.run_next()  # the analysis ends: its follow-up queues the commentary
        assert cjobs.status(jid)["state"] == "queued"
        assert jid not in server.auto_commentary
        cjobs.run_next()
        assert started and cjobs.status(jid)["state"] == "done"
    finally:
        server.shutdown()
        server.server_close()


def test_an_analysed_game_starts_at_once_and_a_plain_post_never(tmp_path: Path) -> None:
    started: list[str] = []
    cjobs = _generator(tmp_path, started)
    table, server, port = _server(tmp_path, cjobs)
    try:
        code, body = _post(port, {"pgn": RATED, "plies": "1-4"})
        jid = body["id"]
        table.run_next()
        assert "commentary" not in body and cjobs.status(jid)["state"] == "idle"
        code, body = _post(port, {"pgn": RATED, "plies": "1-4", "commentary": True})
        assert code == 200 and body["commentary"] == "started"
        assert cjobs.status(jid)["state"] == "queued"
    finally:
        server.shutdown()
        server.server_close()


def test_a_game_with_a_current_commentary_is_not_written_again(tmp_path: Path, monkeypatch) -> None:
    cjobs = _generator(tmp_path, [])
    table, server, port = _server(tmp_path, cjobs)
    try:
        _, body = _post(port, {"pgn": RATED, "plies": "1-4"})
        table.run_next()
        monkeypatch.setattr(server, "has_current_commentary", lambda jid: True)
        code, body = _post(port, {"pgn": RATED, "plies": "1-4", "commentary": True})
        assert body["commentary"] == "exists" and cjobs.status(body["id"])["state"] == "idle"
    finally:
        server.shutdown()
        server.server_close()


def test_without_a_generator_the_post_says_unavailable(tmp_path: Path) -> None:
    table, server, port = _server(tmp_path, None)
    try:
        code, _, raw = call(port, "GET", "/api/games")
        assert json.loads(raw)["commentary"] is False
        code, body = _post(port, {"pgn": RATED, "plies": "1-4", "commentary": True})
        assert code == 202 and body["commentary"] == "unavailable"
        table.run_next()  # the analysis ends with nothing to follow it
        assert not server.auto_commentary
        assert _post(port, {"pgn": RATED, "commentary": "yes"})[0] == 400
    finally:
        server.shutdown()
        server.server_close()


def test_the_listing_says_when_commentary_can_follow(tmp_path: Path) -> None:
    table, server, port = _server(tmp_path, _generator(tmp_path, []))
    try:
        _, _, raw = call(port, "GET", "/api/games")
        assert json.loads(raw)["commentary"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_a_model_can_be_picked_for_the_commentary(tmp_path: Path) -> None:
    """UI-4: the listing names the models; a posted game and the commentary route take one; a
    model the server does not offer is refused."""

    seen: list[str] = []

    def runner(pgn, data_dir, stockfish, config, *, ply_range, cancel_event, on_update):
        seen.append(config.model)
        return {"reason": "done", "totals": {"cost": 0.0}, "accepted": 0}

    config = CommentaryConfig(enabled=True, model="claude-haiku-5-5", cost_limit=1.0,
                              extra_models=("claude-sonnet-5-5",))  # fmt: skip
    cjobs = CommentaryJobs(tmp_path, "stockfish", config, runner=runner)
    table, server, port = _server(tmp_path, cjobs)
    try:
        _, _, raw = call(port, "GET", "/api/games")
        assert [m["id"] for m in json.loads(raw)["commentary_models"]] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
        code, body = _post(port, {"pgn": RATED, "plies": "1-4", "commentary": True,
                                  "commentary_model": "claude-sonnet-5-5"})  # fmt: skip
        jid = body["id"]
        table.run_next()
        assert cjobs.status(jid)["model"] == "claude-sonnet-5-5"
        cjobs.run_next()
        assert seen == ["claude-sonnet-5-5"]
        route = f"/api/games/{jid}/commentary"
        code, _, raw = call(port, "POST", route, json.dumps({"model": "claude-opus-5-5"}).encode(), JSON)
        assert code == 400
        assert call(port, "POST", route, json.dumps({"model": 5}).encode(), JSON)[0] == 400
        code, _, raw = call(port, "POST", route, json.dumps({"model": "claude-haiku-5-5"}).encode(), JSON)
        assert code == 202 and json.loads(raw)["model"] == "claude-haiku-5-5"
        assert _post(port, {"pgn": RATED, "commentary": True, "commentary_model": ""})[0] == 400
    finally:
        server.shutdown()
        server.server_close()
