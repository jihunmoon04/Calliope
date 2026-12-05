"""MH (agent-mh-implementation.md): the runner's default model, Anthropic's cache marks and the cached
tokens in the usage."""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tools.rx import claude as rx_claude
from tools.rx import model as rx_model
from tools.rx import run as rx_run

TOOLS = [{"type": "function", "function": {"name": "ply", "description": "", "parameters": {}}}]


def _messages() -> list[dict]:
    return [
        {"role": "system", "content": "guide"},
        {"role": "user", "content": "task"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c1"}]},
        {"role": "tool", "tool_call_id": "c1", "content": "result"},
    ]


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(rx_model.KEY_VAR, "test-key-not-real")


def _marks(message: dict) -> list:
    content = message.get("content")
    return [part.get("cache_control") for part in content] if isinstance(content, list) else []


def test_the_default_model_is_haiku():
    assert rx_model.DEFAULT_MODEL == "anthropic/claude-haiku-5.5"  # the owner: OpenRouter first
    assert rx_run.RunSpec.__dataclass_fields__["model"].default == rx_model.DEFAULT_MODEL


def test_an_anthropic_request_marks_the_system_and_the_last_text_message(keyed):
    messages = _messages()
    kept = copy.deepcopy(messages)
    body = rx_model.OpenRouter("anthropic/claude-haiku-5.5").body(messages, TOOLS)
    sent = body["messages"]
    assert _marks(sent[0]) == [{"type": "ephemeral"}]
    assert sent[0]["content"][0]["text"] == "guide"
    assert _marks(sent[3]) == [{"type": "ephemeral"}]  # the tool result, the last text
    assert sent[1] == kept[1] and sent[2] == kept[2]  # unmarked, as they were
    assert messages == kept  # the loop's own list is never changed


def test_one_text_message_gets_one_mark(keyed):
    body = rx_model.OpenRouter("anthropic/claude-haiku-5.5").body(
        [{"role": "system", "content": "g"}], []
    )
    assert _marks(body["messages"][0]) == [{"type": "ephemeral"}]


def test_another_provider_is_sent_as_before(keyed):
    messages = _messages()
    body = rx_model.OpenRouter("openai/gpt-6-luna").body(messages, TOOLS)
    assert body["messages"] == messages
    assert sorted(body) == ["messages", "model", "tools"]


def test_cache_off_sends_no_marks(keyed):
    """MH review F1: the marks are made in one place and switched there."""

    messages = _messages()
    body = rx_model.OpenRouter("anthropic/claude-haiku-5.5", cache=False).body(messages, TOOLS)
    assert body["messages"] == messages


def test_the_session_id_is_sent_when_given(keyed):
    """MH review F2: a run's id keeps its requests on one provider (OpenRouter's sticky key)."""

    with_id = rx_model.OpenRouter("anthropic/claude-haiku-5.5", session_id="01RUN").body(
        _messages(), []
    )
    assert with_id["session_id"] == "01RUN"
    assert "session_id" not in rx_model.OpenRouter("anthropic/claude-haiku-5.5").body(
        _messages(), []
    )


def test_a_run_passes_its_id_and_cache_switch(keyed, monkeypatch):
    seen = {}

    class Stop(Exception):
        pass

    def fake(model, reasoning_effort=None, *, cache=True, session_id=None, judge=False):
        seen.update(model=model, cache=cache, session_id=session_id)
        raise Stop

    monkeypatch.setattr(rx_run, "make_model", fake)  # TB-D C1: the client is made by name
    monkeypatch.setattr(rx_run.shutil, "copytree", lambda *a, **k: None)
    monkeypatch.setattr(rx_run.Path, "rglob", lambda self, pattern: iter(()))
    spec = rx_run.RunSpec(arm="A", set_name="validation", game="g", pgn="", moments=[],
                          base=rx_run.Path("base"), records=rx_run.Path("records"),
                          work=rx_run.Path("work"), cache=False)  # fmt: skip
    with pytest.raises(Stop):
        import anyio

        anyio.run(rx_run._run, spec, "01RUNID", None, rx_run.Path("work/01RUNID"), {})
    assert seen == {"model": rx_model.DEFAULT_MODEL, "cache": False, "session_id": "01RUNID"}


def test_the_usage_keeps_cached_tokens(keyed, monkeypatch):
    doc = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
           "usage": {"prompt_tokens": 1000, "completion_tokens": 10, "cost": 0.001,
                     "prompt_tokens_details": {"cached_tokens": 900, "cache_write_tokens": 100}}}  # fmt: skip
    monkeypatch.setattr(rx_model.OpenRouter, "_post", lambda self, body: doc)
    reply = rx_model.OpenRouter("anthropic/claude-haiku-5.5").complete(_messages(), TOOLS)
    assert reply.usage["cached_tokens"] == 900
    assert reply.usage["cache_write_tokens"] == 100
    assert reply.usage["input_tokens"] == 1000


@pytest.fixture
def fake_sdk(tmp_path, monkeypatch):
    """Use the real request subprocess and pipes with an SDK that makes no network calls."""

    (tmp_path / "anthropic.py").write_text(
        """\
import os
import time
from pathlib import Path

Path(__file__).with_name(f"ready-{os.getpid()}").touch()

class Anthropic:
    def __init__(self, **kwargs):
        self.messages = self

    def create(self, *, value=None, entered=None):
        if entered is not None:
            Path(entered).touch()
            time.sleep(60)
        self.value = value
        return self

    count_tokens = create

    def to_dict(self):
        return {"pid": os.getpid(), "key": os.environ.get("ANTHROPIC_API_KEY"), "value": self.value}
""",
        encoding="utf-8",
    )
    paths = [str(tmp_path), os.environ.get("PYTHONPATH", "")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, paths)))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(rx_model, "_request_pool_closed", False)
    yield tmp_path
    rx_model._close_request_pool()


def _call_sdk(call="create", timeout=10, cancel_event=None, **body):
    return rx_claude.call_in_child({"provider": "claude", "call": call, "body": body},
                                  timeout, cancel_event)  # fmt: skip


def _spare_child():
    assert rx_model._spare is not None
    return rx_model._spare[0]


def _wait_for_file(path: Path) -> None:
    deadline = time.monotonic() + 10
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert path.exists()


def test_a_spare_preloads_then_serves_only_one_request(fake_sdk):
    first = _call_sdk()
    spare = _spare_child()
    _wait_for_file(fake_sdk / f"ready-{spare.pid}")
    assert spare.poll() is None  # imported the SDK without a payload

    second = _call_sdk("count_tokens")
    assert second["pid"] == spare.pid != first["pid"]
    assert spare.poll() == 0
    replacement = _spare_child()
    assert _call_sdk()["pid"] == replacement.pid != spare.pid


def test_env_file_invalidates_the_spare(fake_sdk):
    assert _call_sdk()["key"] is None
    old_spare = _spare_child()
    env_file = fake_sdk / "request.env"
    env_file.write_text("ANTHROPIC_API_KEY=late-test-key\n", encoding="utf-8")
    rx_model.read_env_file(env_file)

    answer = _call_sdk()
    assert answer["key"] == "late-test-key" and answer["pid"] != old_spare.pid
    assert old_spare.poll() is not None and old_spare.stdin.closed
    assert _call_sdk()["key"] == "late-test-key"  # the replacement has the new environment


def test_concurrent_calls_each_take_their_own_child(fake_sdk):
    first = _call_sdk()
    spare = _spare_child()
    barrier = threading.Barrier(4)

    def call(value):
        barrier.wait(timeout=10)
        return _call_sdk(value=value)

    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(call, range(4)))
    assert [answer["value"] for answer in answers] == list(range(4))
    pids = {answer["pid"] for answer in answers}
    assert len(pids) == 4 and spare.pid in pids and first["pid"] not in pids
    assert _spare_child().pid not in pids


@pytest.mark.parametrize("with_cancel_event", [False, True])
def test_a_checked_out_spare_is_killed_at_its_deadline(fake_sdk, with_cancel_event):
    _call_sdk()
    spare = _spare_child()
    cancel = threading.Event() if with_cancel_event else None
    with pytest.raises(rx_model.ModelTimeout):
        _call_sdk(timeout=0.1, cancel_event=cancel, entered=str(fake_sdk / "entered"))
    returncode = spare.poll()
    assert returncode is not None and returncode != 0
    assert _call_sdk()["pid"] != spare.pid


def test_cancelling_a_request_kills_its_child_and_keeps_the_refill(fake_sdk):
    _call_sdk()
    spare = _spare_child()
    cancel = threading.Event()
    entered = fake_sdk / "entered"
    with ThreadPoolExecutor(max_workers=1) as pool:
        call = pool.submit(_call_sdk, cancel_event=cancel, entered=str(entered))
        try:
            _wait_for_file(entered)
            replacement = _spare_child()
        finally:
            cancel.set()
        with pytest.raises(rx_model.ModelCancelled):
            call.result(timeout=10)
    assert spare.poll() is not None
    assert _call_sdk()["pid"] == replacement.pid != spare.pid


def test_the_idle_spare_is_killed_and_reaped_at_exit(fake_sdk):
    code = """\
import atexit

@atexit.register
def observe_after_cleanup():
    print(spare.returncode, spare.stdin.closed, spare.stdout.closed, spare.stderr.closed)

from tools.rx import model
from tools.rx.claude import call_in_child

call_in_child({"provider": "claude", "call": "create", "body": {}}, 10)
spare = model._spare[0]
assert spare.poll() is None
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=rx_model.REPO,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0 and not proc.stderr
    returncode, *closed = proc.stdout.split()
    assert int(returncode) != 0 and closed == ["True", "True", "True"]
