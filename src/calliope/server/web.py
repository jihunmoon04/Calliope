"""The HTTP API (AS-D §6): fixed routes, JSON answers, the viewer page at the root.

Every path is relative to the server root, so the page and the API work under any prefix a
proxy adds (`/proxy/<port>/`, a domain root). The app has no authentication: it binds loopback,
and the proxy in front authenticates (AS-D S8).
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import threading
from collections.abc import Iterable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from calliope.server.cache import canonical
from calliope.server.commentary import CommentaryStore, game_key, listing, with_commentary
from calliope.server.context import VERSION as CONTEXT_VERSION
from calliope.server.context import game_context
from calliope.server.files import atomic_write, read_or_none
from calliope.server.jobs import Jobs, QueueFull
from calliope.server.pipeline import InputError, parse_game

MAX_BODY = 256 * 1024
GAME = re.compile(r"^/api/games/([0-9a-f]{64})$")
RESULT = re.compile(r"^/api/games/([0-9a-f]{64})/result$")
COMMENTARY = re.compile(r"^/api/games/([0-9a-f]{64})/commentary$")  # AG-D §8
COMMENTARY_JOB = re.compile(r"^/api/games/([0-9a-f]{64})/commentary/job$")
COMMENTARY_CANCEL = re.compile(r"^/api/games/([0-9a-f]{64})/commentary/cancel$")
CONTEXT = re.compile(r"^/api/games/([0-9a-f]{64})/context$")  # CX-1: opening names, tablebase verdicts
POSITIONAL = re.compile(r"^/api/games/([0-9a-f]{64})/positional$")  # PX-D §5: the positional cards
IMMUTABLE = "private, max-age=31536000, immutable"
# UI-1, UI-5: the viewer's fonts, icons and app manifest, by name from `viewer/` only; no other
# file is served
STATIC = re.compile(r"^/(fonts/[A-Za-z0-9][A-Za-z0-9_.-]*\.woff2|icons/[A-Za-z0-9][A-Za-z0-9_.-]*\.(?:png|ico)"
                    r"|manifest\.webmanifest)$")  # fmt: skip
STATIC_TYPES = {".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon",
                ".webmanifest": "application/manifest+json"}  # fmt: skip
FONT_CACHE = "public, max-age=604800"
_DEFAULT_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

log = logging.getLogger(__name__)


def _normalize_host(value: str) -> str | None:
    """Normalize a Host header (`host[:port]` or `[ipv6][:port]`) to a lowercase hostname."""

    raw = value.strip()
    if not raw or any(ch.isspace() or ch in "/\\@" for ch in raw):
        return None
    if raw.startswith("["):
        match = re.fullmatch(r"\[([^\]]+)\](?::(\d+))?", raw)
        if match is None:
            return None
        host = match[1]
    elif raw.count(":") == 1:
        host, port = raw.rsplit(":", 1)
        if not port.isdigit():
            return None
    elif raw.count(":") > 1:
        try:
            ipaddress.ip_address(raw)
        except ValueError:
            return None
        host = raw
    else:
        host = raw
    host = host.lower()
    return host or None


class CommentaryUnavailable(Exception):
    """AI commentary generation is not configured or cannot run (HTTP 503)."""


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address,
        jobs: Jobs,
        viewer: Path,
        commentary_jobs=None,
        allowed_hosts: Iterable[str] | None = None,
    ) -> None:
        self.jobs = jobs
        self.viewer = viewer
        self.commentary_jobs = commentary_jobs
        trusted = set(_DEFAULT_ALLOWED_HOSTS)
        bound = _normalize_host(str(address[0])) if address and address[0] else None
        if bound and bound not in ("0.0.0.0", "::"):
            trusted.add(bound)
        for host in allowed_hosts or ():
            norm = _normalize_host(str(host))
            if norm:
                trusted.add(norm)
        self.allowed_hosts = frozenset(trusted)
        # UI-6: what the launcher reads to tell an older server from this one (`tools.serve` sets
        # {"version", "pid"}); empty, the listing names nothing
        self.about: dict = {}
        # UX-4: games whose AI commentary starts as soon as their analysis is done
        self.auto_commentary: dict[str, str | None] = {}  # UI-4: with the model picked
        self._auto_lock = threading.Lock()
        # CX-1: the tablebase prober (`calliope.server.context.make_tablebase`), None for none
        self.tablebase = None
        self._context_locks: dict[str, threading.Lock] = {}  # one build a game; the prober is serial
        self._context_guard = threading.Lock()
        # PX-D §5: the positional cards' jobs (`tools.serve.positional.PositionalJobs`), None for none
        self.positional_jobs = None
        super().__init__(address, Handler)

    # -- a game's context from prior data (CX-1) -----------------------------------------------

    def _warm_context(self, jid: str) -> None:
        try:
            self.game_context(jid)
        except Exception as error:  # noqa: BLE001 - the route builds it again when asked
            log.warning("cannot build the context of %s: %s", jid, error)

    def game_context(self, jid: str) -> dict:
        """The game's `calliope_context_v1`, kept in its folder once whole (no tablebase error)
        and built again for another version or another tablebase source."""

        path = self.jobs.games / jid / "context.json"
        identity = getattr(self.tablebase, "identity", None)

        def stored() -> dict | None:
            raw = read_or_none(path)
            try:
                value = json.loads(raw) if raw is not None else None
            except ValueError:
                return None
            if (isinstance(value, dict) and value.get("version") == CONTEXT_VERSION
                    and (value.get("tablebase") or {}).get("identity") == identity):  # fmt: skip
                return value
            return None

        kept = stored()  # a kept context is served at once, whatever another game is building
        if kept is not None:
            return kept
        with self._context_guard:
            lock = self._context_locks.setdefault(jid, threading.Lock())
        with lock:
            kept = stored()  # built by the request this one waited for
            if kept is not None:
                return kept
            parsed = parse_game(self.jobs.pgn(jid))
            context = game_context(parsed.game.start_fen, list(parsed.uci), self.tablebase)
            if "error" not in context["tablebase"]:
                try:
                    atomic_write(path, canonical(context))
                except OSError as error:
                    log.warning("cannot keep the context of %s: %s", jid, error)
            return context

    # -- the positional cards (PX-D §5) ----------------------------------------------------------

    def positional(self, jid: str) -> dict:
        """The game's positional cards and their job's state; without a job runner, the kept cards."""

        pjobs = self.positional_jobs
        if pjobs is not None:
            return pjobs.status(jid)
        raw = read_or_none(self.jobs.games / jid / "positional.json")
        try:
            doc = json.loads(raw) if raw is not None else None
        except ValueError:
            doc = None
        cards = doc.get("cards") if isinstance(doc, dict) and isinstance(doc.get("cards"), list) else []
        return {"available": False, "reason": "국면 해설 생성기가 활성화되지 않았습니다.",
                "state": "done" if doc else "none", "cards": cards}  # fmt: skip

    def start_positional(self, jid: str, model: str | None = None, *, force: bool = False) -> tuple[HTTPStatus, dict]:
        status = self.jobs.status(jid)
        if status is None:
            return HTTPStatus.NOT_FOUND, {"error": "no such game"}
        if status["state"] != "done" or self.jobs.result(jid) is None:
            return HTTPStatus.CONFLICT, {"error": "분석이 완료된 대국만 국면 해설을 만들 수 있습니다."}
        if not self.jobs.matches_current(jid):  # PX-D §21: as the commentary
            return HTTPStatus.CONFLICT, {"error": "이 대국의 분석은 현재 엔진 또는 빌드 기준과 다릅니다. "
                                                  "대국을 다시 분석한 뒤 국면 해설을 만드세요."}  # fmt: skip
        pjobs = self.positional_jobs
        if pjobs is None or not pjobs.capabilities().get("available"):
            reason = pjobs.capabilities().get("reason") if pjobs is not None else None
            return HTTPStatus.SERVICE_UNAVAILABLE, {"error": reason or "국면 해설 생성기가 활성화되지 않았습니다."}
        try:
            answer, active = pjobs.start(jid, model, force=force)
        except ValueError as error:  # a model this server does not write the cards with (§21)
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except RuntimeError as error:  # unavailable, or the queue full
            return HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)}
        return (HTTPStatus.OK if active or answer.get("state") == "done" else HTTPStatus.ACCEPTED), answer

    # -- AI commentary (AG3b; UX-4 starts it after the analysis) ------------------------------

    def commentary_records(self, jid: str) -> tuple[list[dict], list[str], str]:
        """The game's accepted commentaries (newest first), its played moves and its start."""

        parsed = parse_game(self.jobs.pgn(jid))
        store = CommentaryStore(self.jobs.data / "commentary")
        return store.for_game(game_key(parsed.game)), list(parsed.uci), parsed.game.start_fen

    def has_current_commentary(self, jid: str) -> bool:
        """Whether a played ply of the game already has a commentary of its current analysis."""

        try:
            records, played, start_fen = self.commentary_records(jid)
        except InputError:
            return False
        body = self.jobs.result(jid)
        document = json.loads(body) if body is not None else None
        plies = listing(records, played, document, start_fen)["plies"]
        return any(entry.get("stale") is False for entries in plies.values() for entry in entries)

    def start_commentary(self, jid: str, model: str | None = None) -> tuple[HTTPStatus, dict]:
        """Queue the game's AI commentary: (code, status) or (code, {"error": …}). `model`: one
        of the generator's `models` (UI-4), else its default."""

        status = self.jobs.status(jid)
        if status is None:
            return HTTPStatus.NOT_FOUND, {"error": "no such game"}
        if status["state"] != "done" or self.jobs.result(jid) is None:
            return HTTPStatus.CONFLICT, {"error": "분석이 완료된 대국만 AI 해설을 생성할 수 있습니다."}
        if not self.jobs.matches_current(jid):
            return HTTPStatus.CONFLICT, {"error": "이 대국의 분석은 현재 엔진 또는 빌드 기준과 다릅니다. "
                                                  "대국을 다시 분석한 뒤 AI 해설을 생성하세요."}  # fmt: skip
        try:
            parse_game(self.jobs.pgn(jid))
        except InputError:
            return HTTPStatus.CONFLICT, {"error": "the job's game cannot be read"}
        cjobs = self.commentary_jobs
        if cjobs is None:
            return HTTPStatus.SERVICE_UNAVAILABLE, {"error": "AI 해설 생성기가 활성화되지 않았습니다."}
        plies_info = status.get("plies") or {}
        first, last = plies_info.get("first"), plies_info.get("last")
        ply_range = (first, last) if isinstance(first, int) and isinstance(last, int) and first > 0 else None
        try:
            cstatus, active = cjobs.start(jid, self.jobs.pgn(jid), ply_range,
                                          expected_env=self.jobs.environment_of(jid),
                                          **({"model": model} if model else {}))  # fmt: skip
        except (CommentaryUnavailable, QueueFull) as error:
            return HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)}
        except ValueError as error:  # a model this server does not offer
            return HTTPStatus.BAD_REQUEST, {"error": str(error)}
        # PX-D Q3: the positional cards in parallel; on the server's model, not one picked for this
        # game's commentary (§18: Sonnet no better, about 20 times the cost; §21)
        if self.positional_jobs is not None and self.positional_jobs.capabilities().get("available"):
            code, _ = self.start_positional(jid)
            if code not in (HTTPStatus.OK, HTTPStatus.ACCEPTED):
                log.info("positional cards of %s not started (%s)", jid, int(code))
        return (HTTPStatus.OK if active else HTTPStatus.ACCEPTED), cstatus

    def busy(self) -> bool:
        """UI-6: whether an analysis or an AI commentary is queued or running."""

        if any(g.get("state") in ("queued", "running") for g in self.jobs.summaries()):
            return True
        for runner in (self.commentary_jobs, self.positional_jobs):  # PX-D: its cards too
            active = getattr(runner, "active", None)
            if callable(active) and active():
                return True
        return False

    def commentary_available(self) -> bool:
        cjobs = self.commentary_jobs
        return cjobs is not None and bool(cjobs.capabilities().get("available"))

    def commentary_models(self) -> list[dict]:
        """UI-4: the models a game's commentary may be written with, the default first."""

        cjobs = self.commentary_jobs
        if cjobs is None or not self.commentary_available():
            return []
        return list(cjobs.capabilities().get("models") or [])

    def follow_with_commentary(self, jid: str, analysed: bool, model: str | None = None) -> str:
        """UX-4: the AI commentary of a game posted with `commentary: true`. It starts now when
        the analysis is done, else when it ends (`analysis_done`); a game that already has a
        current commentary is not written again. The answer names what happened."""

        if not self.commentary_available():
            return "unavailable"
        if not analysed:
            with self._auto_lock:
                self.auto_commentary[jid] = model
            status = self.jobs.status(jid)  # it may have ended before the game was added
            if status is not None and status["state"] == "done":
                self.analysis_done(jid)
            return "after_analysis"
        if self.has_current_commentary(jid):
            return "exists"
        code, _ = self.start_commentary(jid, model)
        return "started" if code in (HTTPStatus.OK, HTTPStatus.ACCEPTED) else "failed"

    def analysis_done(self, jid: str) -> None:
        """`Jobs.on_done`: build the game's context (CX-1) and start the commentary a finished game
        was posted with."""

        if self.tablebase is not None:  # the tablebase API takes a minute or so: ready when opened
            threading.Thread(target=self._warm_context, args=(jid,), daemon=True).start()
        with self._auto_lock:
            if jid not in self.auto_commentary:
                return
            model = self.auto_commentary.pop(jid)
        if self.has_current_commentary(jid):
            return
        code, body = self.start_commentary(jid, model)
        if code not in (HTTPStatus.OK, HTTPStatus.ACCEPTED):
            log.warning("AI commentary after the analysis of %s did not start: %s", jid,
                        body.get("error"))  # fmt: skip


class Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = "calliope"
    sys_version = ""

    # -- routes -----------------------------------------------------------------------------

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        jobs = self.server.jobs
        if path in ("/", "/index.html"):
            page = self._viewer()
            if page is None:
                return self._error(HTTPStatus.NOT_FOUND, "the viewer page is missing")
            return self._send(HTTPStatus.OK, page, "text/html; charset=utf-8", "no-store")
        if match := STATIC.match(path):
            data = self._static(match[1])
            if data is None:
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            kind = STATIC_TYPES[match[1][match[1].rindex("."):]]
            return self._send(HTTPStatus.OK, data, kind, FONT_CACHE if kind != STATIC_TYPES[".webmanifest"] else "no-cache")
        if path == "/api/games":
            games = {"games": jobs.summaries(),  # UX-4: can it follow?
                     "commentary": self.server.commentary_available(),
                     "commentary_models": self.server.commentary_models()}
            if self.server.about:  # UI-6: the launcher's version check
                games["server"] = dict(self.server.about, busy=self.server.busy())
            return self._json(HTTPStatus.OK, games)
        if match := GAME.match(path):
            status = jobs.status(match[1])
            if status is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            return self._json(HTTPStatus.OK, status)
        if match := RESULT.match(path):
            status = jobs.status(match[1])
            if status is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            body = jobs.result(match[1])
            if body is None:
                return self._json(HTTPStatus.CONFLICT, status)
            if parse_qs(query).get("with") == ["commentary"]:  # built fresh, never stored (§8)
                try:
                    records, played, _ = self._commentary(match[1])
                except InputError:  # as the commentary route (AG2 re-review B2)
                    return self._error(HTTPStatus.CONFLICT, "the job's game cannot be read")
                combined = with_commentary(json.loads(body), records, played)
                return self._json(HTTPStatus.OK, combined)
            return self._send(HTTPStatus.OK, body, "application/json", IMMUTABLE)
        if match := CONTEXT.match(path):  # CX-1
            if jobs.status(match[1]) is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            try:
                return self._json(HTTPStatus.OK, self.server.game_context(match[1]))
            except InputError:
                return self._error(HTTPStatus.CONFLICT, "the job's game cannot be read")
        if match := POSITIONAL.match(path):  # PX-D §5
            if jobs.status(match[1]) is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            return self._json(HTTPStatus.OK, self.server.positional(match[1]))
        if match := COMMENTARY_JOB.match(path):
            if jobs.status(match[1]) is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            cjobs = self.server.commentary_jobs
            if cjobs is None:
                return self._json(
                    HTTPStatus.OK,
                    {
                        "state": "idle",
                        "available": False,
                        "model": None,
                        "reason": "AI 해설 생성기가 활성화되지 않았습니다.",
                    },
                )
            return self._json(HTTPStatus.OK, cjobs.status(match[1]))
        if match := COMMENTARY.match(path):
            if jobs.status(match[1]) is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            try:
                records, played, start_fen = self._commentary(match[1])
            except InputError:  # a damaged job keeps no game to key its commentary by
                return self._error(HTTPStatus.CONFLICT, "the job's game cannot be read")
            body = jobs.result(match[1])
            document = json.loads(body) if body is not None else None
            return self._json(HTTPStatus.OK, listing(records, played, document, start_fen))
        return self._error(HTTPStatus.NOT_FOUND, "not found")

    def _commentary(self, jid: str) -> tuple[list[dict], list[str], str]:
        return self.server.commentary_records(jid)

    def _drain_unread_body(self) -> None:
        """Drain bounded unread request bytes before closing so Windows does not send TCP RST."""

        headers = getattr(self, "headers", None)
        if headers is None or getattr(self, "_body_consumed", False):
            return
        try:
            length = int(headers.get("Content-Length", "0"))
        except ValueError:
            return
        if length <= 0:
            return
        remaining = min(length, 512 * 1024)
        self.connection.settimeout(0.05)
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def finish(self) -> None:
        if getattr(self, "close_connection", False):
            try:
                self.wfile.flush()
            except OSError:
                pass
            self._drain_unread_body()
        super().finish()

    def _read_json_object(self, *, allow_empty: bool = False) -> dict | None:
        kind = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if kind != "application/json":
            self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send application/json")
            return None
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._error(HTTPStatus.LENGTH_REQUIRED, "Content-Length is required")
            return None
        if length < 0:
            self._error(HTTPStatus.BAD_REQUEST, "Content-Length must not be negative")
            return None
        if length > MAX_BODY:
            self.close_connection = True
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "at most 256 KiB")
            return None
        if length == 0 and allow_empty:
            self._body_consumed = True
            return {}
        try:
            raw = self.rfile.read(length)
            self._body_consumed = True
            body = json.loads(raw)
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "the body is not JSON")
            return None
        if not isinstance(body, dict):
            self._error(HTTPStatus.BAD_REQUEST, "the body must be a JSON object")
            return None
        return body

    def _trusted_host(self) -> bool:
        headers = getattr(self, "headers", None)
        if headers is None:
            return False
        host_values = headers.get_all("Host") or []
        if len(host_values) != 1:
            return False
        host = _normalize_host(host_values[0])
        if host not in self.server.allowed_hosts:
            return False
        origin_values = headers.get_all("Origin") or []
        if len(origin_values) > 1:
            return False
        if len(origin_values) == 1:
            try:
                parsed = urlparse(origin_values[0])
                origin_host = (parsed.hostname or "").lower()
            except ValueError:
                return False
            if parsed.scheme not in ("http", "https") or origin_host not in self.server.allowed_hosts:
                return False
        return True

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/games":
            body = self._read_json_object()
            if body is None:
                return
            if not isinstance(body.get("pgn"), str):
                return self._error(HTTPStatus.BAD_REQUEST, "pgn must be a string")
            plies = body.get("plies")
            if plies is not None and not isinstance(plies, str):
                return self._error(HTTPStatus.BAD_REQUEST, "plies must be a string")
            detail = body.get("detail", False)  # DF-D §4.3: each ply's `analysis`
            if not isinstance(detail, bool):
                return self._error(HTTPStatus.BAD_REQUEST, "detail must be a boolean")
            commentary = body.get("commentary", False)  # UX-4: the AI commentary to follow
            if not isinstance(commentary, bool):
                return self._error(HTTPStatus.BAD_REQUEST, "commentary must be a boolean")
            if commentary and not self._trusted_host():  # it spends: as the commentary route
                return self._error(HTTPStatus.FORBIDDEN, "untrusted Host header")
            model = body.get("commentary_model")  # UI-4
            if model is not None and (not isinstance(model, str) or not model.strip()):
                return self._error(HTTPStatus.BAD_REQUEST, "commentary_model must be a non-empty string")
            try:  # RV-1 P3-2: a lone surrogate cannot be stored or hashed
                body["pgn"].encode("utf-8")
                (plies or "").encode("utf-8")
            except (UnicodeEncodeError, AttributeError):
                return self._error(HTTPStatus.BAD_REQUEST, "pgn and plies must be valid Unicode text")
            try:
                status, done = self.server.jobs.submit(body["pgn"], plies or None, detail)
            except InputError as error:
                return self._error(HTTPStatus.BAD_REQUEST, str(error))
            except QueueFull as error:
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, str(error))
            if commentary:
                status = status | {"commentary": self.server.follow_with_commentary(status["id"], done, model)}
            return self._json(HTTPStatus.OK if done else HTTPStatus.ACCEPTED, status)
        if match := COMMENTARY.match(path):
            if not self._trusted_host():
                return self._error(HTTPStatus.FORBIDDEN, "untrusted Host header")
            body = self._read_json_object(allow_empty=True)
            if body is None:
                return
            model = body.get("model")  # UI-4: one of `commentary_models`, else the default
            if model is not None and (not isinstance(model, str) or not model.strip()):
                return self._error(HTTPStatus.BAD_REQUEST, "model must be a non-empty string")
            code, answer = self.server.start_commentary(match[1], model)
            return self._json(code, answer)
        if match := POSITIONAL.match(path):  # PX-D §5: the cards alone, written again with `force`
            if not self._trusted_host():
                return self._error(HTTPStatus.FORBIDDEN, "untrusted Host header")
            body = self._read_json_object(allow_empty=True)
            if body is None:
                return
            model = body.get("model")
            if model is not None and (not isinstance(model, str) or not model.strip()):
                return self._error(HTTPStatus.BAD_REQUEST, "model must be a non-empty string")
            force = body.get("force", False)
            if not isinstance(force, bool):
                return self._error(HTTPStatus.BAD_REQUEST, "force must be a boolean")
            code, answer = self.server.start_positional(match[1], model, force=force)
            return self._json(code, answer)
        if match := COMMENTARY_CANCEL.match(path):
            if not self._trusted_host():
                return self._error(HTTPStatus.FORBIDDEN, "untrusted Host header")
            body = self._read_json_object(allow_empty=True)
            if body is None:
                return
            jid = match[1]
            if self.server.jobs.status(jid) is None:
                return self._error(HTTPStatus.NOT_FOUND, "no such game")
            cjobs = self.server.commentary_jobs
            if cjobs is None:
                return self._error(
                    HTTPStatus.SERVICE_UNAVAILABLE, "AI 해설 생성기가 활성화되지 않았습니다."
                )
            run_id = body.get("run_id")
            if run_id is not None and (not isinstance(run_id, str) or not run_id.strip()):
                return self._error(
                    HTTPStatus.BAD_REQUEST, "run_id must be a non-empty string"
                )
            return self._json(HTTPStatus.OK, cjobs.cancel(jid, run_id=run_id))
        return self._error(HTTPStatus.NOT_FOUND, "not found")

    # -- answers ----------------------------------------------------------------------------

    def _viewer(self) -> bytes | None:
        try:
            return (self.server.viewer / "index.html").read_bytes()
        except OSError:
            return None

    def _static(self, rel: str) -> bytes | None:
        try:
            return (self.server.viewer / rel).read_bytes()
        except OSError:
            return None

    def _json(self, code: HTTPStatus, value) -> None:
        data = json.dumps(value, ensure_ascii=False).encode()
        self._send(code, data, "application/json; charset=utf-8", "no-store")

    def _error(self, code: HTTPStatus, message: str) -> None:
        self._json(code, {"error": message})

    def _send(self, code: HTTPStatus, data: bytes, kind: str, cache: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args) -> None:
        """One line per request: method, path, code; never a body (AS-D §6.3)."""

        log.info("%s %s", self.address_string(), format % args)


def serve(
    jobs: Jobs,
    viewer: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    commentary_jobs=None,
    allowed_hosts: Iterable[str] | None = None,
) -> Server:
    return Server(
        (host, port),
        jobs,
        viewer,
        commentary_jobs=commentary_jobs,
        allowed_hosts=allowed_hosts,
    )
