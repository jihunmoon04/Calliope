"""`python -m tools.serve`: the analysis server on loopback (AS-D §8).

Open it through a proxy that authenticates: code-server's `/proxy/<port>/` (with the trailing
slash) during development, a Caddy site with `basic_auth` later. The engine is
`CALLIOPE_STOCKFISH_PATH`; the data directory holds PGNs with players' names and stays outside
the repository.
"""

from __future__ import annotations

import argparse
import ipaddress
import logging
import math
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from calliope.server import MAX_LOADED, MAX_LOADED_MB, MAX_POSITION_RECORDS, MAX_STORE_SEARCHES
from calliope.server.context import make_tablebase
from calliope.server.jobs import Jobs
from calliope.server.pipeline import EngineSlot
from calliope.server.web import serve

from .commentary import (
    DEFAULT_COST_LIMIT,
    DEFAULT_HARNESS_REVISION,
    CommentaryJobs,
    resolve_config,
    resolve_stockfish_path,
    summary_writer,
)
from .positional import PositionalJobs

REPO = Path(__file__).resolve().parents[2]
VIEWER = REPO / "viewer"
DATA = Path.home() / ".local" / "share" / "calliope"
# where a downloaded Stockfish is looked for, under the repository (UX-1): the folder the setup
# used (`.venv/stockfish19/…`) and a `stockfish*` folder at the root
STOCKFISH_GLOBS = (".venv/stockfish*/**/stockfish*", "stockfish*/**/stockfish*")


def _engine_file(path: Path) -> bool:
    if not path.is_file() or not path.name.lower().startswith("stockfish"):
        return False
    if os.name == "nt":
        return path.suffix.lower() == ".exe"
    return path.suffix == "" and os.access(path, os.X_OK)


def find_stockfish(root: Path = REPO, environ: dict[str, str] | None = None) -> str | None:
    """The engine binary: `CALLIOPE_STOCKFISH_PATH`, then `stockfish` on PATH, then a Stockfish
    unpacked under the repository (`STOCKFISH_GLOBS`, first by name)."""

    env = os.environ if environ is None else environ
    named = (env.get("CALLIOPE_STOCKFISH_PATH") or "").strip()
    if named:
        return named
    found = shutil.which("stockfish")
    if found:
        return found
    for pattern in STOCKFISH_GLOBS:
        for path in sorted(root.glob(pattern)):
            if _engine_file(path):
                return str(path)
    return None


def already_running(url: str, timeout: float = 1.0) -> bool:
    """Whether a Calliope server already answers at `url` (its game listing)."""

    import json
    import urllib.request

    try:
        with urllib.request.urlopen(url + "api/games", timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(body, dict) and isinstance(body.get("games"), list)


# UI-6: the code a server runs, so the launcher can tell an older running server from this one
VERSION_TREES = ("src/calliope", "tools/serve", "tools/rx", "tools/mcp", "tools/positional")


def code_version(root: Path = REPO) -> str:
    """A digest of the Python sources a server runs (the viewer is read per request)."""

    import hashlib

    digest = hashlib.sha256()
    for tree in VERSION_TREES:
        for path in sorted((root / tree).rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def running_listing(url: str, timeout: float = 2.0) -> dict:
    """The running server's game listing, or {}."""

    import json
    import urllib.request

    try:
        with urllib.request.urlopen(url + "api/games", timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return body if isinstance(body, dict) else {}


def running_busy(url: str, listing: dict) -> bool:
    """Whether the running server is analysing or commenting a game. An older server that does not
    say so is asked per game (its analyses in the listing, each game's commentary job)."""

    import json
    import urllib.request

    about = listing.get("server")
    if isinstance(about, dict) and "busy" in about:
        return bool(about["busy"])
    games = [g for g in listing.get("games") or [] if isinstance(g, dict)]
    if any(g.get("state") in ("queued", "running") for g in games):
        return True
    for game in games:
        try:
            with urllib.request.urlopen(f"{url}api/games/{game.get('id')}/commentary/job", timeout=2.0) as r:
                job = json.loads(r.read().decode("utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(job, dict) and job.get("state") in ("queued", "running"):
            return True
    return False


def listening_pid(port: int, run=subprocess.run, platform: str | None = None) -> int | None:
    """The process listening on a local `port` (an older server that does not name its pid):
    `netstat -ano` on Windows, `lsof` elsewhere; None when it cannot be told."""

    platform = sys.platform if platform is None else platform
    try:
        if platform == "win32":
            out = run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                parts = line.split()
                if (len(parts) >= 5 and parts[3].upper() == "LISTENING"
                        and parts[1].rsplit(":", 1)[-1] == str(port)):  # fmt: skip
                    return int(parts[4])
            return None
        if not shutil.which("lsof"):
            return None
        out = run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True, timeout=10).stdout
        first = out.split()
        return int(first[0]) if first else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def stop_server(pid: int, url: str, wait: float = 10.0) -> bool:
    """Stop the older server and wait until its port no longer answers."""

    import signal
    import time

    if pid == os.getpid():
        return False
    try:
        os.kill(pid, signal.SIGTERM)  # TerminateProcess on Windows
    except OSError:
        return False
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if not already_running(url, timeout=0.5):
            return True
        time.sleep(0.25)
    return False


def replace_older(url: str, port: int) -> str:
    """UI-6, with `--open` and a server already answering: "current" (open it), "busy" (an older
    one is working on a game: open it), "stuck" (it could not be stopped: open it) or "replaced"
    (it was stopped: start this one)."""

    listing = running_listing(url)
    about = listing.get("server") if isinstance(listing.get("server"), dict) else {}
    if about.get("version") == code_version():
        return "current"
    if running_busy(url, listing):
        return "busy"
    pid = about.get("pid") if isinstance(about.get("pid"), int) else listening_pid(port)
    if not pid or not stop_server(pid, url):
        return "stuck"
    return "replaced"


def model_notice(model: str | None, environ: dict[str, str] | None = None) -> str | None:
    """A warning when a Claude API key is set but the auto-detected model goes to OpenRouter
    (the `anthropic` package is missing), so spending there is never a surprise."""

    import importlib.util

    env = os.environ if environ is None else environ
    if not model or model.startswith("claude-") or not (env.get("ANTHROPIC_API_KEY") or "").strip():
        return None
    if importlib.util.find_spec("anthropic") is not None:
        return None
    return ("warning: ANTHROPIC_API_KEY is set but the `anthropic` package is missing, so AI "
            f"commentary uses OpenRouter ({model}); install it with pip install -e \".[agent]\"")


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _browser_url(host: str, port: int) -> str:
    if host == "0.0.0.0":
        display = "127.0.0.1"
    elif host == "::":
        display = "[::1]"
    elif ":" in host and not host.startswith("["):
        display = f"[{host}]"
    else:
        display = host
    return f"http://{display}:{port}/"


# UI-5: the app opens in its own window (Edge or Chrome with `--app`), not as a browser tab
_APP_BROWSERS = {
    "win32": (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
              r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
              r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
              r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    "darwin": ("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
               "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
}  # fmt: skip
_APP_BROWSER_NAMES = ("microsoft-edge", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


def app_browser(env=None, platform: str | None = None, exists=os.path.isfile, which=shutil.which) -> str | None:
    """A Chromium browser that can open an app window: `CALLIOPE_APP_BROWSER`, else Edge or Chrome
    where they are installed; None when there is none (the default browser opens a tab instead)."""

    environ = os.environ if env is None else env
    override = (environ.get("CALLIOPE_APP_BROWSER") or "").strip()
    if override:
        return override if exists(override) else None
    platform = sys.platform if platform is None else platform
    for raw in _APP_BROWSERS.get(platform, ()):
        path = os.path.expandvars(raw) if platform == "win32" else raw
        if "%" not in path and exists(path):
            return path
    if platform not in _APP_BROWSERS:
        for name in _APP_BROWSER_NAMES:
            found = which(name)
            if found:
                return found
    return None


def app_command(browser: str, url: str) -> list[str]:
    return [browser, f"--app={url}", "--window-size=1440,900"]


def open_app(url: str, mode: str = "app") -> str:
    """Open the viewer: an app window when a browser for it is found, else a tab. Says which."""

    if mode == "app":
        browser = app_browser()
        if browser:
            try:
                subprocess.Popen(app_command(browser, url), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)  # fmt: skip
                return "app"
            except OSError as error:
                logging.getLogger(__name__).warning("cannot open an app window: %s", error)
    webbrowser.open(url)
    return "tab"


def _schedule_browser_open(url: str, mode: str = "app") -> threading.Timer:
    def _launch() -> None:
        try:
            open_app(url, mode)
        except (OSError, webbrowser.Error) as error:
            logging.getLogger(__name__).warning("cannot open browser: %s", error)

    timer = threading.Timer(0.05, _launch)
    timer.daemon = True
    timer.start()
    return timer


def close_engines(jobs: Jobs, slot: EngineSlot, timeout: float = 1) -> bool:
    """The engines are closed only once the worker has ended, the one ahead first (PF-D §4.2);
    a job still running keeps both, and the process's exit ends them."""

    if not jobs.stop(timeout=timeout):
        logging.getLogger(__name__).warning("a job is still running: its engines end with the "
                                            "process")  # fmt: skip
        return False
    if jobs.prefetch is not None:
        jobs.prefetch.close()
    slot.close()
    return True


def main(argv: list[str] | None = None) -> int:
    from calliope.facts import FactEngineError
    from calliope.facts.search import StockfishEngine

    parser = argparse.ArgumentParser(prog="python -m tools.serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--viewer", type=Path, default=VIEWER)
    parser.add_argument(  # CX-1: endgame verdicts beside the analysis
        "--tablebase",
        default=os.environ.get("CALLIOPE_TABLEBASE", "lichess"),
        help='"lichess" (the Lichess tablebase API, answers kept under DATA/tablebase), a folder of '
        'Syzygy files, or "off" (env CALLIOPE_TABLEBASE)',
    )
    parser.add_argument(  # PX-D §5: the positional cards beside the AI commentary
        "--positional-index",
        type=Path,
        default=None,
        help="the reference games' index (default DATA/positional/index.sqlite; built by "
        "`python -m tools.positional.index build`); without it, no positional cards",
    )
    parser.add_argument("--no-positional", action="store_true", help="no positional cards")
    # the ply cache (CC-D §2.3, §3.2)
    parser.add_argument(
        "--verify-writes",
        action="store_true",
        help="replay every stored ply and compare its bytes (off by default)",
    )
    parser.add_argument(
        "--max-loaded", type=int, default=MAX_LOADED, help="loaded plies kept in memory (0: none)"
    )
    parser.add_argument(
        "--max-loaded-mb",
        type=int,
        default=MAX_LOADED_MB,
        help="estimated memory of the kept plies, MB (0: none)",
    )
    # the process's searches and POSITION records (PF-D §2, §3)
    parser.add_argument(
        "--max-store-searches",
        type=int,
        default=MAX_STORE_SEARCHES,
        help="engine searches kept in memory, least recently used dropped first",
    )
    parser.add_argument(
        "--max-position-records",
        type=int,
        default=MAX_POSITION_RECORDS,
        help="POSITION fact records kept in memory, least recently used dropped first",
    )
    parser.add_argument(
        "--prefetch-engines",
        type=int,
        default=1,
        help="engines that survey a job's played positions ahead of its analysis (0: none)",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="optional KEY=value file loaded before reading engine/API keys",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="LLM model for AI commentary (default: auto-detect from API keys)",
    )
    parser.add_argument(
        "--cost-limit",
        type=float,
        default=DEFAULT_COST_LIMIT,
        help="stop threshold for LLM spend per game in USD; last request may exceed it (default: 1.0)",
    )
    parser.add_argument(
        "--no-commentary",
        action="store_true",
        help="disable the AI commentary generator in the web app",
    )
    parser.add_argument(
        "--harness-revision",
        type=int,
        choices=(19, 20, 21, 22, 23, 24),
        default=DEFAULT_HARNESS_REVISION,
        help="harness revision for AI commentary generation (default: %(default)s)",
    )
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        help="additional trusted Host header value(s) for reverse proxies (repeatable)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="open the local viewer: its own app window (Edge or Chrome), else a browser tab",
    )
    parser.add_argument(
        "--open-mode",
        choices=("app", "tab"),
        default="app",
        help="with --open: an app window (default) or a tab of the default browser",
    )
    args = parser.parse_args(argv)
    if args.prefetch_engines not in (0, 1):
        parser.error("--prefetch-engines is 0 or 1")
    if args.max_loaded < 0 or args.max_loaded_mb < 0:
        parser.error("--max-loaded and --max-loaded-mb are at least 0")
    if args.max_store_searches < 1 or args.max_position_records < 1:
        parser.error("--max-store-searches and --max-position-records are at least 1")
    if not math.isfinite(args.cost_limit) or args.cost_limit <= 0:
        parser.error("--cost-limit must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.env_file is not None:
        from tools.rx.model import read_env_file

        try:
            read_env_file(args.env_file.expanduser())
        except OSError as error:
            print(f"error: cannot read env file {args.env_file}: {error}", file=sys.stderr)
            return 2
    url = _browser_url(args.host, args.port)
    if args.open and args.port and already_running(url):
        outcome = replace_older(url, args.port)  # UI-6: an older server is replaced
        if outcome != "replaced":
            note = {"current": "opening it",
                    "busy": "an older version is still working on a game: opening it (restart it when the game is done)",
                    "stuck": "an older version could not be stopped: opening it"}[outcome]  # fmt: skip
            print(f"Calliope is already running on {url}: {note}", file=sys.stderr)
            _schedule_browser_open(url, args.open_mode).join()
            return 0
        print(f"An older Calliope on {url} was stopped: starting this version", file=sys.stderr)
    path = find_stockfish()
    if not path:
        print("error: Stockfish not found: set CALLIOPE_STOCKFISH_PATH to the Stockfish 19 binary, "
              "or unpack Stockfish into a `stockfish` folder in the repository", file=sys.stderr)
        return 2
    path = resolve_stockfish_path(path)
    if not _loopback(args.host):
        print(f"warning: listening on {args.host}: the app has no authentication; "
              "put a proxy that authenticates in front of it", file=sys.stderr)  # fmt: skip
    slot = EngineSlot(lambda: StockfishEngine.start(path))
    # started by the first job with two or more plies to analyse (PF-D §4.2)
    ahead = EngineSlot(lambda: StockfishEngine.start(path)) if args.prefetch_engines else None
    try:
        # starts the engine: a bad binary stops here
        jobs = Jobs(args.data.expanduser(), slot, verify_writes=args.verify_writes,
                    max_loaded=args.max_loaded, max_loaded_mb=args.max_loaded_mb,
                    max_store_searches=args.max_store_searches,
                    max_position_records=args.max_position_records,
                    ahead_slot=ahead)  # fmt: skip
    except (FactEngineError, OSError) as error:
        print(f"error: the engine cannot be started: {error}", file=sys.stderr)
        return 2
    jobs.recover()
    jobs.start()
    commentary_config = resolve_config(
        enabled=not args.no_commentary,
        model=args.model,
        cost_limit=args.cost_limit,
        harness_revision=args.harness_revision,
    )
    commentary_jobs = CommentaryJobs(args.data.expanduser(), path, commentary_config)
    try:
        server = serve(
            jobs,
            args.viewer,
            args.host,
            args.port,
            commentary_jobs=commentary_jobs,
            allowed_hosts=args.allow_host,
        )
    except OSError as error:
        print(f"error: cannot listen on {args.host}:{args.port}: {error}", file=sys.stderr)
        close_engines(jobs, slot)
        return 2
    server.about = {"version": code_version(), "pid": os.getpid()}  # UI-6: the launcher's check
    positional_jobs = PositionalJobs(  # PX-D §5: in parallel with the commentary, on its default model
        args.data.expanduser(), path, commentary_config.model, index=args.positional_index,
        enabled=commentary_config.enabled and not args.no_positional,
        reason=commentary_config.reason if not commentary_config.enabled else "국면 해설이 꺼져 있습니다 (--no-positional).",
    )  # fmt: skip
    server.positional_jobs = positional_jobs
    if positional_jobs.enabled:
        positional_jobs.start_worker()
        print(f"positional cards: enabled (index: {positional_jobs.index})", file=sys.stderr)
    else:
        print(f"positional cards: disabled ({positional_jobs.reason})", file=sys.stderr)
    try:  # CX-1
        server.tablebase = make_tablebase(args.tablebase, args.data.expanduser())
    except (OSError, ValueError) as error:
        print(f"tablebase: off ({error})", file=sys.stderr)
    if getattr(server.tablebase, "source", None) == "lichess":  # say what leaves the machine
        print("tablebase: the Lichess API; endgame positions of seven pieces or fewer (FEN only) are "
              "sent to tablebase.lichess.ovh (--tablebase off or PATH to keep them here)", file=sys.stderr)
    jobs.on_done = server.analysis_done  # UX-4: a game posted with its commentary; CX-1: its context
    if commentary_config.enabled:
        commentary_jobs.start_worker()
        # change log 2026-12-05: each ply's summary written as its analysis is read or made, so the
        # first commentary job's overview reads them instead of replaying the game
        jobs.on_loaded = summary_writer(jobs.cache)
    bound_port = server.server_address[1]
    url = _browser_url(args.host, bound_port)
    print(f"Calliope on {url} (data: {args.data})", file=sys.stderr)
    if commentary_config.enabled:
        print(
            f"AI commentary: enabled (model: {commentary_config.model}, "
            f"stop threshold: ~${commentary_config.cost_limit:.2f})",
            file=sys.stderr,
        )
        notice = model_notice(commentary_config.model)
        if notice:
            print(notice, file=sys.stderr)
    else:
        print(f"AI commentary: disabled ({commentary_config.reason})", file=sys.stderr)
    open_timer = _schedule_browser_open(url, args.open_mode) if args.open else None
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if open_timer is not None:
            open_timer.cancel()
        server.server_close()
        commentary_jobs.stop(timeout=5)
        positional_jobs.stop(timeout=5)
        close_engines(jobs, slot)
        logging.getLogger(__name__).info("ply cache: %s, kept %s", jobs.cache.counts,
                                         jobs.cache.kept())  # fmt: skip
        logging.getLogger(__name__).info("searches kept %d, POSITION records kept %d "
                                         "(%d hits, %d computed)", len(jobs.store),
                                         len(jobs.memo), jobs.memo.hits,
                                         jobs.memo.misses)  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
