"""UX-1: the one-step start. Stockfish found without the environment variable, an app already
running opened instead of a second one, a warning when the Claude API key cannot be used, and the
launch scripts present."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools.serve import __main__ as serve_main

ROOT = Path(__file__).resolve().parents[2]


def _engine(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


def test_find_stockfish_prefers_the_variable_then_path_then_the_repository(tmp_path, monkeypatch) -> None:
    name = "stockfish-x86-64.exe" if os.name == "nt" else "stockfish-x86-64"
    unpacked = _engine(tmp_path / ".venv" / "stockfish19" / "stockfish" / name)
    _engine(tmp_path / ".venv" / "stockfish19" / "stockfish" / "README.md")
    monkeypatch.setattr(serve_main.shutil, "which", lambda _: None)
    assert serve_main.find_stockfish(tmp_path, {"CALLIOPE_STOCKFISH_PATH": "/opt/sf"}) == "/opt/sf"
    assert serve_main.find_stockfish(tmp_path, {}) == str(unpacked)
    monkeypatch.setattr(serve_main.shutil, "which", lambda _: "/usr/bin/stockfish")
    assert serve_main.find_stockfish(tmp_path, {}) == "/usr/bin/stockfish"


def test_find_stockfish_in_a_root_folder_and_none_when_absent(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(serve_main.shutil, "which", lambda _: None)
    assert serve_main.find_stockfish(tmp_path, {}) is None
    name = "stockfish.exe" if os.name == "nt" else "stockfish"
    found = _engine(tmp_path / "stockfish_19" / "bin" / name)
    assert serve_main.find_stockfish(tmp_path, {}) == str(found)


def test_already_running_is_false_where_nothing_listens() -> None:
    assert serve_main.already_running("http://127.0.0.1:9/", timeout=0.2) is False


def test_already_running_reads_the_game_listing(monkeypatch) -> None:
    class Reply:
        def __init__(self, body: bytes) -> None:
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            return None

        def read(self) -> bytes:
            return self.body

    import urllib.request

    seen = []
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda url, timeout: seen.append(url) or Reply(b'{"games": []}'))  # fmt: skip
    assert serve_main.already_running("http://127.0.0.1:8765/") is True
    assert seen == ["http://127.0.0.1:8765/api/games"]
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: Reply(b"<html>"))
    assert serve_main.already_running("http://127.0.0.1:8765/") is False


def test_open_with_an_app_already_running_opens_it_and_starts_nothing(monkeypatch, capsys) -> None:
    opened = []
    monkeypatch.setattr(serve_main, "already_running", lambda url: True)
    monkeypatch.setattr(serve_main, "replace_older", lambda url, port: "current")  # UI-6: this version
    monkeypatch.setattr(serve_main.webbrowser, "open", opened.append)
    monkeypatch.setattr(serve_main, "app_browser", lambda: None)  # no app window here: a tab
    monkeypatch.setattr(serve_main, "find_stockfish", lambda: pytest.fail("no engine is started"))
    assert serve_main.main(["--open", "--port", "8799"]) == 0
    assert opened == ["http://127.0.0.1:8799/"]
    assert "already running" in capsys.readouterr().err


def test_model_notice_only_when_the_claude_key_goes_unused(monkeypatch) -> None:
    import importlib.util

    key = {"ANTHROPIC_API_KEY": "set"}
    assert serve_main.model_notice("claude-haiku-5-5", key) is None
    assert serve_main.model_notice("anthropic/claude-haiku-5.5", {}) is None
    assert serve_main.model_notice(None, key) is None
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda n: None if n == "anthropic" else real(n))
    notice = serve_main.model_notice("anthropic/claude-haiku-5.5", key)
    assert notice and "OpenRouter" in notice and "anthropic" in notice
    monkeypatch.setattr(importlib.util, "find_spec", lambda n: object())
    assert serve_main.model_notice("anthropic/claude-haiku-5.5", key) is None


def test_the_launch_scripts_run_the_server_with_open() -> None:
    cmd = (ROOT / "start-calliope.cmd").read_text(encoding="utf-8")
    ps1 = (ROOT / "tools" / "serve" / "start.ps1").read_text(encoding="utf-8")
    sh = (ROOT / "start-calliope.sh").read_text(encoding="utf-8")
    assert "tools\\serve\\start.ps1" in cmd
    assert '"-m", "tools.serve", "--open"' in ps1 and "--env-file" in ps1
    assert "-m tools.serve --open" in sh and "--env-file" in sh
    assert ps1.isascii() and cmd.isascii()  # Windows PowerShell 5.1 reads a BOM-less script as ANSI


def test_open_prefers_an_app_window(monkeypatch) -> None:
    """UI-5: Edge or Chrome opens the app in its own window (`--app`); without one, a tab."""

    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    places = {"%ProgramFiles(x86)%": r"C:\Program Files (x86)", "%ProgramFiles%": r"C:\Program Files",
              "%LocalAppData%": r"C:\Users\me\AppData\Local"}  # fmt: skip

    def expand(raw: str) -> str:
        for name, value in places.items():
            raw = raw.replace(name, value)
        return raw

    monkeypatch.setattr(serve_main.os.path, "expandvars", expand)
    assert serve_main.app_browser(env={}, platform="win32", exists=lambda p: p == edge) == edge
    assert serve_main.app_browser(env={}, platform="win32", exists=lambda p: False) is None
    assert serve_main.app_browser(env={"CALLIOPE_APP_BROWSER": "/x/edge"}, exists=lambda p: p == "/x/edge") == "/x/edge"
    linux = serve_main.app_browser(env={}, platform="linux", exists=lambda p: False,
                                   which=lambda n: "/usr/bin/" + n if n == "chromium" else None)  # fmt: skip
    assert linux == "/usr/bin/chromium"
    assert serve_main.app_command("edge", "http://127.0.0.1:8765/")[:2] == ["edge", "--app=http://127.0.0.1:8765/"]

    launched, tabs = [], []
    monkeypatch.setattr(serve_main.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    monkeypatch.setattr(serve_main.webbrowser, "open", tabs.append)
    monkeypatch.setattr(serve_main, "app_browser", lambda: "edge")
    assert serve_main.open_app("http://127.0.0.1:8765/") == "app" and launched and not tabs
    assert serve_main.open_app("http://127.0.0.1:8765/", "tab") == "tab" and tabs == ["http://127.0.0.1:8765/"]
    monkeypatch.setattr(serve_main, "app_browser", lambda: None)
    assert serve_main.open_app("http://127.0.0.1:8765/") == "tab"


def test_the_shortcut_installer_points_at_the_launcher_and_the_icon() -> None:
    """UI-5: install-calliope-shortcut.cmd makes Desktop and Start-menu shortcuts that run the
    launcher minimized with the app's icon."""

    cmd = (ROOT / "install-calliope-shortcut.cmd").read_text(encoding="utf-8")
    ps1 = (ROOT / "tools" / "serve" / "shortcut.ps1").read_text(encoding="utf-8")
    assert r"tools\serve\shortcut.ps1" in cmd and cmd.isascii() and ps1.isascii()
    assert "start-calliope.cmd" in ps1 and r"viewer\icons\calliope.ico" in ps1 and "WindowStyle = 7" in ps1
    assert (ROOT / "viewer" / "icons" / "calliope.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_an_older_running_server_is_replaced_unless_it_is_working(monkeypatch) -> None:
    """UI-6: `--open` with a server already answering opens it when it runs this code; an older
    one is stopped (by the pid it names, else the port's listener) unless it is analysing or
    commenting a game."""

    mine = serve_main.code_version()
    assert len(mine) == 16 and mine == serve_main.code_version()
    stopped = []
    monkeypatch.setattr(serve_main, "stop_server", lambda pid, url: stopped.append(pid) or True)
    monkeypatch.setattr(serve_main, "listening_pid", lambda port: 4321)
    url = "http://127.0.0.1:8765/"

    def outcome(listing, busy=False):
        monkeypatch.setattr(serve_main, "running_listing", lambda u: listing)
        monkeypatch.setattr(serve_main, "running_busy", lambda u, l: busy)
        return serve_main.replace_older(url, 8765)

    assert outcome({"games": [], "server": {"version": mine, "pid": 7, "busy": False}}) == "current"
    assert outcome({"games": [], "server": {"version": "old", "pid": 7}}, busy=True) == "busy" and not stopped
    assert outcome({"games": [], "server": {"version": "old", "pid": 7}}) == "replaced" and stopped == [7]
    assert outcome({"games": []}) == "replaced" and stopped == [7, 4321]  # no version: the port's pid
    monkeypatch.setattr(serve_main, "stop_server", lambda pid, url: False)
    assert outcome({"games": []}) == "stuck"



def test_busy_is_read_from_the_listing_or_asked_per_game(monkeypatch) -> None:
    import io
    import json as _json

    assert serve_main.running_busy("u/", {"server": {"busy": True}}) is True
    assert serve_main.running_busy("u/", {"games": [{"id": "a", "state": "running"}]}) is True
    answers = {"u/api/games/a/commentary/job": {"state": "idle"}, "u/api/games/b/commentary/job": {"state": "running"}}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=0: Reply(_json.dumps(answers[url]).encode()))
    assert serve_main.running_busy("u/", {"games": [{"id": "a", "state": "done"}]}) is False
    assert serve_main.running_busy("u/", {"games": [{"id": "a", "state": "done"}, {"id": "b", "state": "done"}]}) is True


def test_the_listener_of_a_port_is_found_on_windows() -> None:
    out = ("  Proto  Local Address          Foreign Address        State           PID\n"
           "  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1012\n"
           "  TCP    127.0.0.1:8765         0.0.0.0:0              LISTENING       23024\n"
           "  TCP    127.0.0.1:8765         127.0.0.1:50000        ESTABLISHED     23024\n")  # fmt: skip
    from types import SimpleNamespace

    run = lambda *a, **k: SimpleNamespace(stdout=out)
    assert serve_main.listening_pid(8765, run=run, platform="win32") == 23024
    assert serve_main.listening_pid(9999, run=run, platform="win32") is None
