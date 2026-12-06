"""PX-D P2 (§5): the positional cards' jobs for the local server.

One worker runs `tools.positional.writer` for a game at a time. A run starts with the game's AI
commentary, in parallel with it and on its model (owner, Q3), or alone. Its cards are kept in the
game's folder (`positional.json`); a game whose kept cards were written with the same index, guide
and model is not written again unless asked.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from calliope.server.files import atomic_write, read_or_none

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class PositionalJob:
    id: str
    model: str
    state: str = "queued"  # queued | running | done | failed
    error: str | None = None
    created: str = ""
    finished: str | None = None


def default_index(data: Path) -> Path:
    return data / "positional" / "index.sqlite"


class PositionalJobs:
    """In-memory single-worker queue; `writer(game_dir, model)` is injected for tests."""

    def __init__(self, data: Path, stockfish_path: str | None, model: str | None, *,
                 index: Path | None = None, enabled: bool = True, reason: str | None = None,
                 writer=None) -> None:  # fmt: skip
        self.data = data.expanduser().resolve()
        self.games = self.data / "games"
        self.index = (index or default_index(self.data)).expanduser()
        self.stockfish_path = stockfish_path
        self.model = model
        self.reason = reason
        self.identity_of_index: str | None = None
        if enabled and model and writer is None:
            try:
                from tools.positional.index import Index

                ix = Index(self.index)
                self.identity_of_index = ix.identity()
                ix.con.close()
            except Exception as error:  # noqa: BLE001 - no index, no cards
                enabled, self.reason = False, f"참고 대국 색인이 없습니다 ({self.index}): {error}"
        self.enabled = bool(enabled and model)
        if not model and not self.reason:
            self.reason = "AI 해설 모델이 설정되지 않았습니다."
        self.writer = writer if writer is not None else self._write
        self.lock = threading.Condition()
        self.jobs: dict[str, PositionalJob] = {}
        self.queue: list[str] = []
        self._thread: threading.Thread | None = None
        self._stopping = False

    # -- answers -------------------------------------------------------------------------------

    def capabilities(self) -> dict:
        return {
            "available": self.enabled,
            "reason": None if self.enabled else self.reason,
            "model": self.model,
        }

    def active(self) -> bool:
        with self.lock:
            return any(j.state in ("queued", "running") for j in self.jobs.values())

    def _stored(self, jid: str) -> dict | None:
        raw = read_or_none(self.games / jid / "positional.json")
        try:
            doc = json.loads(raw) if raw is not None else None
        except ValueError:
            return None
        return doc if isinstance(doc, dict) and isinstance(doc.get("cards"), list) else None

    def _current(self, doc: dict | None, model: str) -> bool:
        from tools.positional.writer import GUIDE

        ident = (doc or {}).get("identity") or {}
        return (doc is not None and doc.get("state") == "done" and ident.get("guide") == GUIDE
                and ident.get("model") == model and ident.get("index") == self.identity_of_index)  # fmt: skip

    def status(self, jid: str) -> dict:
        with self.lock:
            job = self.jobs.get(jid)
            running = (
                None
                if job is None
                else {"state": job.state, "error": job.error, "model": job.model}
            )
        doc = self._stored(jid)
        out = {"available": self.enabled, "reason": None if self.enabled else self.reason,
               "state": "done" if doc else "none", "cards": (doc or {}).get("cards", []),
               "created": (doc or {}).get("created"), "model": ((doc or {}).get("identity") or {}).get("model")}  # fmt: skip
        if running and running["state"] in ("queued", "running", "failed"):
            out |= running
        return out

    # -- the queue -----------------------------------------------------------------------------

    def start(
        self, jid: str, model: str | None = None, *, force: bool = False
    ) -> tuple[dict, bool]:
        """Queue the game's cards: (status, whether a job was already queued or running). A game
        whose kept cards are current is not written again unless `force`."""

        model = model or self.model
        if not self.enabled or not model:
            raise RuntimeError(self.reason or "국면 해설을 만들 수 없습니다.")
        with self.lock:
            job = self.jobs.get(jid)
            if job is not None and job.state in ("queued", "running"):
                return self.status_locked(jid), True
        if not force and self._current(self._stored(jid), model):
            return self.status(jid), False
        with self.lock:
            self.jobs[jid] = PositionalJob(id=jid, model=model, created=_now())
            self.queue.append(jid)
            self.lock.notify_all()
        return self.status(jid), False

    def status_locked(self, jid: str) -> dict:
        job = self.jobs[jid]
        doc = self._stored(jid)
        return {"available": self.enabled, "state": job.state, "model": job.model, "error": job.error,
                "cards": (doc or {}).get("cards", []), "created": (doc or {}).get("created")}  # fmt: skip

    def start_worker(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._work, name="calliope-positional", daemon=True
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> bool:
        with self.lock:
            self._stopping = True
            self.queue.clear()
            self.lock.notify_all()
        if self._thread is not None:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    def run_next(self) -> bool:
        with self.lock:
            if not self.queue or self._stopping:
                return False
            job = self.jobs[self.queue.pop(0)]
            job.state = "running"
        try:
            out = self.writer(self.games / job.id, job.model)
            atomic_write(self.games / job.id / "positional.json",
                         json.dumps(out, ensure_ascii=False, indent=1).encode("utf-8"))  # fmt: skip
            state, error = "done", None
        except Exception as e:  # noqa: BLE001 - a failed run leaves the game without cards
            log.warning("positional cards of %s failed: %s", job.id, e)
            state, error = "failed", f"{type(e).__name__}: {e}"
        with self.lock:
            job.state, job.error, job.finished = state, error, _now()
        return True

    def _work(self) -> None:
        while True:
            with self.lock:
                while not self.queue and not self._stopping:
                    self.lock.wait()
                if self._stopping:
                    return
            self.run_next()

    def _write(self, game_dir: Path, model: str) -> dict:
        """The writer on the index, the engine (filter 1) and the model's client."""

        import chess.engine

        from tools.positional.index import Index
        from tools.positional.writer import EFFORT, ENGINES, MAX_TOKENS, write
        from tools.rx.model import is_claude

        if is_claude(model):
            from tools.rx.claude import Claude

            client = Claude(model, reasoning_effort=EFFORT, max_tokens=MAX_TOKENS)
        else:
            from tools.rx.model import OpenRouter

            client = OpenRouter(model, reasoning_effort=EFFORT)
        engines = [chess.engine.SimpleEngine.popen_uci(self.stockfish_path) for _ in range(ENGINES)] \
            if self.stockfish_path else None  # fmt: skip
        try:
            return write(game_dir, Index(self.index), engine=engines, model=model, client=client)
        finally:
            for e in engines or []:
                e.quit()
