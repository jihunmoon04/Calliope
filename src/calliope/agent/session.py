"""The server process's work (AG-D §2, AG4-D): its games, trees, handles and budget, and the
tools' work.

A game id is derived from the game and resolves from its record (AG4-D §2), so it names the same
game in every process or is refused. The work state stays in the process and is bounded (§3.3):
the games it holds, least recently used first, each owning its facts tree and handles; projected analyses are a cache reloaded from the ply cache. The budget is the process's,
over a rolling window (§3).

Stored analyses are read-only: plies come from the ply cache or are analysed through the
pipeline's per-ply path and put into it (AG-D §3.3). Facts come from one engine-less facts tree per
game, rooted at the game's start, every asked path extended into it (§3.4). Searches run in
one-node search trees opened at the searched position. Every engine call the process causes goes
through its metering port (§3.5).
"""

from __future__ import annotations

import copy
import functools
import hashlib
import importlib
import itertools
import json
import logging
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import chess
import chess.pgn

from calliope.facts import (
    EXPLORED,
    NONE,
    Defined,
    EngineProfile,
    EngineResultStore,
    EnsureRequest,
    ExchangeFacts,
    ExpansionSpec,
    ExtendRequest,
    FactEngine,
    FactEngineError,
    InputLine,
    NotApplicable,
    OpenRequest,
    PositionRecords,
    RootSpec,
    SessionBudget,
    Unavailable,
    material_flow,
)
from calliope.facts import Color as FactColor
from calliope.reasoning import Reasoner, build_digest, expected
from calliope.reasoning import exposed as exposed_v1
from calliope.results import EngineRun, GameInput, GameMove, PlyInput, game_result
from calliope.server import (
    MAX_LOADED,
    MAX_LOADED_MB,
    CommentaryStore,
    EngineSlot,
    InputError,
    JobFailed,
    ParsedGame,
    PlyCache,
    StoreFailed,
    analyse_ply,
    board_size,
    canonical,
    normalized_ply,
    parse_game,
    plies_range,
    with_commentary,
)

from .board import Board
from .board import canonical as canonical_record
from .brief import VIEWS as BRIEF_VIEWS
from .brief import brief_families
from .budget import (
    Budget,
    BudgetError,
    EngineLock,
    Limits,
    MeteredSlot,
    SearchBudgetExhausted,
)
from .build import text as prompt_text
from .digest import DigestTooLarge, bounded, digest, numbered, score_text
from .games import (
    MAX_BYTES,
    SHORT,
    GameError,
    Records,
    encode,
    from_record,
    game_id,
    parse_id,
    record_of,
)
from .handles import Entry, HandleError, HandleExpired, Handles, is_handle
from .jobs import ACTIVE, WAIT_LIMIT, GameJobs, Job
from .lines import (
    analysis_score,
    changed_by_move,
    disagrees,
    end_score,
    for_side,
    ledger,
    outcome,
    ranking,
    square_entry,
    terminal_score,
    terminal_status,
)
from .messages_ko import korean, violations_ko
from .projection import identity, project
from .remarks import proposition_part
from .sentences import SENTENCE_KINDS, MoveNumberError, read_move

DEFAULT_FAMILIES = ("status", "material", "pieces")
EXPLORE_FAMILIES = ("status", "pieces", "exchange")
COMPARE_LENGTH = 16  # TO-D §3: plies a line of `compare_lines`, by default
COMPARE_MAX = 32  # TO-D §3 (review C3): at most
COMPARE_CANDIDATES = 4  # LT-D §3: candidates a call, at most
SQUARES_MAX = 8  # LT-D §4: squares a call, at most
SQUARES_NOTE = (
    "attackers and defenders are every piece (upper case White, lower case Black); a pinned one "
    "is marked with its pinner; can_move_there: the attacker may legally move to the square now "
    "(null for the side not to move, whose legal moves the record does not observe); "
    "changed_by_move: lost, gained and kept by piece identity against the position before the move; "
    "cite a defence or an attack by the pieces record's ref"
)
CONTINUE_LENGTH = 8  # LT-D §2: plies `continue: "engine"` appends, by default
CONTINUE_MAX = 16  # LT-D §2: at most
RANKING_UNITS = {
    "for_mover": "the score of a search after the move, in the view of the side that played it "
    "(+ is better for it; {mate: n}: n > 0 mates for it); a move that ends the game: its terminal "
    "status from the board",
    "vs_played": "for the mover against the move played (+ = better)",
}
COMPARE_UNITS = {
    "material": "points_v1, White's view, the position before the move = 0",
    "score": "White's view; end_score is the search at ply end_score_at of the line (score_ref)",
}
SHOW_LIMIT = 200  # plies whose records one `show_game` carries (AG6-D §6.1)
GAME_PATH_PLIES = 600  # the game path's games (AG6-D §3.6, AS-D's MAX_PLIES)
LINES_LIMIT = 200  # ply lines of one overview (AG6-D §3.3)
OVERVIEW_LIMIT = 48_000  # characters of an overview as sent (AG6-D §3.6)
HEADER_CAP = 200  # a header value in the overview and the board (AG6-D §3.6)
MOMENTS = 16  # AG6-D §3.3; LM-D §2: = MAX_ITEMS; saved 4–5 at a time (LM-D A1)
VIEW_LIMIT = 768 * 1024  # bytes of the board's document (AG6-D §6.2)
RECORD_LIMIT = 64 * 1024  # one ply's record on the board (AG6-D §6.2)
STOP_SECONDS = 120  # the job worker's time to end when the session closes (review B1)
PREWARM_QUEUE = 4  # held games waiting for the prewarm; the oldest is dropped past it
VIEWS = ("digest", "full")  # `ply` / `judge_move` (AG6-D §3.2, §3.4)
MAX_ITEMS = 16  # subjects in one submission (AG6-D §5.2)
MAX_PROPOSITIONS = 32  # in one commentary (AG6-D §5.3)
MAX_PROPOSITION_ID = 32  # characters
MAX_BOARD_BYTES = 64 * 1024  # one commentary as the board carries it (AG6-D §5.3)
SCORE_UNITS = {"cp": "cp_white", "mate": "mate_white", "expected": "expected_2000_side_to_move"}
# a ply's summary kept beside its pair (`PlyCache.store_summary`, A1): read only when written in
# this format by the same source, so a summary made by other code is rebuilt, never served
SUMMARY_FORMAT = "ply_summary_v1"  # changed with `_ply_summary` or the record it reads
SUMMARY_SOURCES = ("calliope.facts", "calliope.reasoning", "calliope.results", "calliope.server",
                   "calliope.agent.session", "calliope.agent.digest", "calliope.agent.remarks")  # fmt: skip


@functools.cache
def summary_stamp() -> str | None:
    """SUMMARY_FORMAT and the sha256 of the source a ply's summary is made by (the packages and
    modules SUMMARY_SOURCES names, every `.py` file of a package): what a persisted summary is
    written with and read against. None when a source cannot be read: nothing is persisted."""

    digest = hashlib.sha256(SUMMARY_FORMAT.encode())
    try:
        for name in SUMMARY_SOURCES:
            origin = Path(importlib.import_module(name).__file__)
            top = origin.parent
            files = sorted(top.rglob("*.py")) if origin.name == "__init__.py" else [origin]
            for path in files:
                digest.update(f"\0{name}/{path.relative_to(top).as_posix()}\0".encode())
                digest.update(path.read_bytes())
    except (OSError, TypeError):  # TypeError: a module without a file
        return None
    return f"{SUMMARY_FORMAT}:{digest.hexdigest()}"


def ply_record(parsed: ParsedGame, ply: int, loaded, identity, profile: EngineProfile,
               analysis: bool = True) -> dict:  # fmt: skip
    """One ply's record of the game document, from its loaded pair."""

    document = game_result(parsed.game, EngineRun(identity, profile),
                           [PlyInput(ply, loaded.analysis, loaded.rendered, loaded.bundle)],
                           analysis=analysis)  # fmt: skip
    return document["plies"][0]


def write_ply_summary(cache: PlyCache, parsed: ParsedGame, ply: int, key: str, loaded, identity,
                      profile: EngineProfile) -> dict | None:  # fmt: skip
    """The ply's summary made from a pair already in memory, as a replay makes it
    (`Session._replay_summary`), persisted beside the pair (A1) unless the file already holds it.
    The web app's analysis job calls it for every ply (`analyse_game`'s `on_loaded`), so a
    commentary job's first `game_overview` reads every summary instead of replaying the game.
    None when the source cannot be stamped (nothing is written); an `OSError` is the caller's."""

    stamp = summary_stamp()
    if stamp is None:
        return None
    summary = _ply_summary(ply_record(parsed, ply, loaded, identity, profile, analysis=False))
    digests = tuple(summary["bundle"])
    if cache.stored_summary(key, stamp, digests) != summary:
        cache.store_summary(key, stamp, digests, summary)
    return summary


class AgentError(ValueError):
    """A request the session cannot answer (a tool error with this message)."""


def pgn_of(fen: str | None, moves: list[str]) -> str:
    """A PGN without tags for a start position and moves (SAN or UCI)."""

    try:
        board = chess.Board(fen) if fen else chess.Board()
    except ValueError as error:
        raise AgentError(f"the FEN cannot be read: {error}") from error
    game = chess.pgn.Game()
    game.headers.clear()
    if fen:
        game.setup(board)
    node = game
    for ply, text in enumerate(moves, start=1):
        move = parse_move(board, text, ply)
        node = node.add_variation(move)
        board.push(move)
    return str(game)


def parse_move(board: chess.Board, text: str, ply: int) -> chess.Move:
    try:
        return read_move(board, text)  # UCI, SAN or numbered SAN (PW-D §2)
    except MoveNumberError as error:
        raise AgentError(f"move {ply}: {error}") from error
    except ValueError as error:
        raise AgentError(f"move {ply} ({text!r}) is not legal in {board.fen()}") from error


WHOLE_GAME = (
    "to analyse the whole game, open it without `plies` and call `analyze_game`, "
    "which analyses it in the background"
)  # a range over the per-call bound


@dataclass
class Game:
    """A game held in memory, with its work state (AG4-D §3.3)."""

    key: str
    parsed: ParsedGame  # `from_record` of its record (§2.4)
    facts: object | None = None  # its facts tree, opened on first use
    lines: int = 0  # facts-tree line labels used
    facts_nodes: int = 0  # the nodes it holds: search trees are not kept (review B3)


@dataclass
class Session:
    data: Path
    start: Callable[[], object]  # starts the engine (an EnginePort)
    limits: Limits = field(default_factory=Limits)
    profile: EngineProfile = field(default_factory=EngineProfile)
    clock: Callable[[], float] = time.monotonic  # the budget's window (tests inject one)
    verify_writes: bool = False  # the ply cache's replay on every write (CC-D §2.3)
    max_loaded: int = MAX_LOADED  # pairs the ply cache keeps loaded (CC-D §3.2)
    max_loaded_mb: int = MAX_LOADED_MB
    recorder: object | None = None  # the run record's tools layer, or None (RX1-D §2)
    root_overrides: dict[str, RootSpec] = field(default_factory=dict)
    # a held game's cached plies summarized in the background (`_start_prewarm`): `game_overview`
    # then reads kept summaries instead of replaying every ply (about 0.55 s a ply); a ply whose
    # summary is persisted beside its pair (A1) is read from that file, in any process
    prewarm: bool = False

    def __post_init__(self) -> None:
        self._expanded: list | None = None  # the last commentary's propositions as checked (N5)
        # the prewarm (`_start_prewarm`): one worker over a queue of held games, each once. A
        # game's lock lives while it is queued, prewarmed or worked on (review N4)
        self._summary_locks: dict[str, threading.Lock] = {}  # by game key: one replay a ply
        self._summary_guard = threading.Lock()  # the locks, marks, queue, holds and worker
        self._prewarmed: set[str] = set()
        # key, parsed moves, engine build, the hold it was queued for
        self._prewarm_queue: deque[tuple[str, ParsedGame, tuple, int]] = deque()
        self._prewarm_worker: threading.Thread | None = None
        self._prewarm_active: str | None = None  # the key the worker is on
        self._prewarm_stop = threading.Event()
        self._summary_store_failed = False  # a persisted summary could not be written: logged once
        self._holds = itertools.count(1)  # a hold's number: an evicted and reopened game is
        self._hold_of: dict[str, int] = {}  # another hold, whose prewarm is its own (review N5)
        self.budget = Budget(self.limits, self.clock)
        # one engine (AG6-D §4.3, §4.4): the tools see it through AG4-D's meter, the jobs through
        # their own; every use of it is under the fair engine lock
        self.engine_slot = EngineSlot(self.start)
        self.slot = MeteredSlot(self.engine_slot, self.budget.meter)
        self.engine_lock = EngineLock()
        self.jobs = GameJobs(self.limits, self._job_ply, self._job_cached, self.engine_slot,
                             self.clock)  # fmt: skip
        self.read: dict[str, set[int]] = {}  # plies whose digest was served, by game key (§7)
        self.boards: dict[str, dict[tuple, dict]] = {}  # served board items (AG8-D §6.2)
        self.board_tokens: dict[str, dict[str, object]] = {}  # game → `b` ref → its `proves`'
        # tokens (MS-D §8.3): what a sentence citing the item by handle may write
        self.moments: dict[str, list[int]] = {}  # the moments of the last overview, by game key
        self.cache = PlyCache(self.data / "plies", verify_writes=self.verify_writes,
                              max_loaded=self.max_loaded, max_loaded_mb=self.max_loaded_mb)  # fmt: skip
        self.store = CommentaryStore(self.data / "commentary")
        self.records = Records(self.data / "agent" / "games")
        self.handles = Handles()
        self.held: OrderedDict[str, Game] = OrderedDict()  # by key, least recently used first
        self.facts_engine = FactEngine()
        # the analyses' searches and POSITION records, for every ply and job (PF-D §2, §3); not
        # `explore`'s search engine, whose store is its own (AG4-D §3.3)
        self.analysis_store = EngineResultStore(self.limits.max_analysis_searches)
        self.position_records = PositionRecords(self.limits.max_position_records)
        # the search engine and its result store, the process's (re-review N1): what it holds
        # is asked of it (`survey_stored`, `stored_results`; re-review N2)
        self._search_engine: tuple[object, FactEngine] | None = None
        self._build: tuple[object, object, str] | None = None
        # projected and stored analyses by bundle, least recently used first: a cache (§3.3)
        self.analyses: OrderedDict[str, tuple[dict, object]] = OrderedDict()
        self.explored = 0

    def close(self) -> None:
        """The jobs first, then the engine (review B1): the engine is closed only once the worker
        has ended, under the engine lock; a worker that does not end in STOP_SECONDS keeps it
        (the process's exit ends both)."""

        log = logging.getLogger(__name__)
        self._prewarm_stop.set()  # before the jobs: both are asked to stop at once
        started = time.monotonic()
        if not self.jobs.stop(timeout=STOP_SECONDS):
            log.error("the job worker did not end in %s s: the engine is left to it", STOP_SECONDS)
            return
        worker = self._prewarm_worker
        if worker is not None:  # what is left of the one deadline; it never uses the engine
            worker.join(timeout=max(0.0, STOP_SECONDS - (time.monotonic() - started)))
        log.info("ply cache: %s, kept %s", self.cache.counts, self.cache.kept())
        with self.engine_lock:
            self.slot.close()

    def environment(self) -> dict:
        """Current engine, profile and reasoning build identity (matches server job environments)."""

        port, _, digest = self._engine_build()
        return {
            "engine": list(port.identity.fingerprint()),
            "profile": list(self.profile.fingerprint()),
            "build": digest,
        }

    def _parsed_from_record(self, key: str, record: dict) -> ParsedGame:
        parsed = from_record(record)
        override = self.root_overrides.get(key)
        if (
            override is not None
            and override.fen is not None
            and chess.Board(override.fen).fen() == record["start_fen"]
        ):
            return replace(parsed, root=override)
        return parsed

    # -- games (AG4-D §2.3, §3.3) -----------------------------------------------------------

    def game(self, game_id: str, hold: bool = True) -> Game:
        """The game an id names, or `GameError`. Work tools hold it (most recently used, making
        room as §3.3 says); read-only tools (`hold=False`) use a held game without touching the
        LRU, or a transient one built from the record (G6)."""

        digits = parse_id(game_id)
        if len(digits) > SHORT:
            key = digits
        else:  # a short id always lists the records, even for a held game (review B1)
            found = self._candidates(digits)
            if not found:
                raise GameError(f"no game {game_id} (open it with open_game)")
            if len(found) > 1:
                full = ", ".join(sorted(f"g-{k}" for k in found))
                raise GameError(f"game id {game_id} is ambiguous; use the full id given by "
                                f"open_game or its game_key: {full}")  # fmt: skip
            key = found.pop()
        game = self.held.get(key)
        if game is not None:
            if hold:
                self.held.move_to_end(key)
                if self.prewarm:
                    self._start_prewarm(game)
            return game
        game = Game(key, self._parsed_from_record(key, self.records.load(key)))
        if hold:
            self._hold(game)
        return game

    def _candidates(self, digits: str) -> set[str]:
        """The keys a short id may name: its records, and held games whose record is gone."""

        return {*self.records.keys(digits), *(k for k in self.held if k.startswith(digits))}

    def game_id(self, key: str) -> str:
        """The id `open_game` returns (§2.1): the short form, or the full one on a clash."""

        return game_id(key, short=not self._candidates(key[:SHORT]) - {key})

    def _hold(self, game: Game) -> None:
        self.held[game.key] = game
        self._room(game)
        if self.prewarm:
            with self._summary_guard:
                self._hold_of[game.key] = next(self._holds)
            self._start_prewarm(game)

    def _room(self, game: Game, nodes: int = 0, tree: bool = False, handles: int = 0) -> None:
        """Make room for work on `game` that adds `nodes` (to its facts tree when `tree`) and
        `handles` (§3.3): past the per-tree limit the call is refused; past a process limit the
        least recently used other game is evicted, and the call is refused when its own game
        alone passes it."""

        limits = self.limits
        if tree and game.facts_nodes + nodes > limits.max_nodes_per_tree:
            raise BudgetError(f"the game's facts tree refuses {nodes} new nodes: it holds "
                              f"{game.facts_nodes} of {limits.max_nodes_per_tree}")  # fmt: skip

        def over() -> str | None:
            if len(self.held) > limits.max_open_games:
                return f"{limits.max_open_games} games held"
            if sum(g.facts_nodes for g in self.held.values()) + nodes > limits.max_nodes_total:
                return f"{limits.max_nodes_total} nodes in all trees"
            if len(self.handles) + handles > limits.max_handles:
                return f"{limits.max_handles} handles"
            return None

        while over() is not None:
            victim = next((k for k in self.held if k != game.key), None)
            if victim is None:
                raise BudgetError(f"the game alone would pass the process's limit of {over()}")
            self._evict(victim)

    def _evict(self, key: str) -> None:
        """Put a game away with all its work state: its facts tree, its handles and the board
        items its digests served (AG8-D §6.2)."""

        self.held.pop(key)
        self.handles.drop(key)
        self.boards.pop(key, None)
        self.board_tokens.pop(key, None)
        with self._summary_guard:  # its prewarm, queued or marked, goes too (review N2)
            self._prewarmed.discard(key)
            self._hold_of.pop(key, None)  # a running prewarm of it stops at its next ply
            kept = [entry for entry in self._prewarm_queue if entry[0] != key]
            self._prewarm_queue.clear()
            self._prewarm_queue.extend(kept)
            self._drop_lock(key)

    def _serve(self, game: Game, items: list[tuple[str, dict, dict, object, dict]]) -> None:
        """Serve `(prefix, source, address, item, target)`: each target gets the item's `ref`.
        Room is made only for the handles not served before (review B1)."""

        keys = [(prefix, source, address) for prefix, source, address, *_ in items]
        self._room(game, handles=self.handles.fresh(game.key, keys))
        for prefix, source, address, item, target in items:
            target["ref"] = self.handles.serve(prefix, game.key, source, address, item)
            if self.recorder is not None:  # RX1-D §2: each new handle with its binding
                self.recorder.handle(self.handles.resolve(target["ref"]))

    def _serve_optional(
        self, game: Game, items: list[tuple[str, dict, dict, object, dict]]
    ) -> bool:
        """Serve auxiliary handles only when they fit inside the handle limit without evicting."""

        keys = [(prefix, source, address) for prefix, source, address, *_ in items]
        fresh = self.handles.fresh(game.key, keys)
        if fresh and len(self.handles) + fresh > self.limits.max_handles:
            return False
        self._serve(game, items)
        return True

    def _left(self, game: Game) -> dict:
        return self.budget.left() | {"nodes": self.limits.max_nodes_per_tree - game.facts_nodes}

    def resolve(self, ref: str, game: Game) -> Entry:
        """A handle of `game`; one bound to an analysis the cache dropped is reloaded from the ply
        cache, or refused as expired (§3.3)."""

        entry = self.handles.resolve(ref, game.key)
        if entry.source.get("kind") == "analysis":
            try:
                self.analysis(game, entry.source)
            except HandleExpired as error:
                raise HandleExpired(f"{ref} expired: {error}") from error
        return entry

    def open_game(
        self,
        pgn: str | None = None,
        fen: str | None = None,
        moves: list[str] | None = None,
        plies: str | None = None,
        on_ply: Callable[[int, int, str], None] | None = None,
    ) -> dict:
        """Read a game, write its record (AG4-D §2.2) and return its id (§2.1). The game worked
        on is `from_record` of the record (§2.4); a game already held is reused as it is."""

        if (pgn is None) == (fen is None and moves is None):
            raise AgentError("give either `pgn`, or `fen` and/or `moves`")
        text = pgn if pgn is not None else pgn_of(fen, moves or [])
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise AgentError(f"the game text has more than {MAX_BYTES} bytes")
        try:
            read = parse_game(text)
        except InputError as error:
            raise AgentError(str(error)) from error
        record = record_of(read.game)
        size = len(encode(record))
        if size > MAX_BYTES:  # before any work on the game (§2.2)
            raise GameError(f"the game's record would have {size} bytes, over {MAX_BYTES}")
        key = record["game_key"]
        game = self.held.get(key)
        parsed = game.parsed if game is not None else self._parsed_from_record(key, record)
        try:
            wanted = plies_range(plies, len(parsed.sans)) if plies else range(0)
        except InputError as error:
            raise AgentError(str(error)) from error
        if plies and (not wanted or wanted.start < 1):  # the analysis server's rule (`checked`)
            raise AgentError(f"the ply range {plies!r} is outside the game's "
                             f"{len(parsed.sans)} plies")  # fmt: skip
        cached = {ply: self._cached(parsed, ply) for ply in range(1, len(parsed.sans) + 1)}
        uncached = [p for p in wanted if not cached[p]]
        try:
            self.budget.admit_analyses(uncached)
        except BudgetError as error:
            if len(uncached) <= self.limits.max_uncached_plies_per_call:
                raise
            raise BudgetError(f"{error}; {WHOLE_GAME}", error.retry_after_seconds) from error
        self.records.create(record)  # once it is read and admitted
        if game is None:
            game = Game(key, parsed)
            self._hold(game)
        else:
            self.held.move_to_end(key)
        summaries, refused = {}, None
        for done, ply in enumerate(wanted, start=1):
            try:
                record, was_cached, _ = self._analysed(game, parsed, ply)
            except BudgetError as error:  # AG6-D F13: what was analysed is answered with it
                if not summaries:
                    raise
                refused = {"ply": ply, "message": str(error)}
                if error.retry_after_seconds is not None:
                    refused["retry_after_seconds"] = error.retry_after_seconds
                break
            summaries[ply] = _summary(record)
            cached[ply] = True
            if on_ply is not None:
                on_ply(done, len(wanted), f"ply {ply} {parsed.sans[ply - 1]}"
                       f"{' (cached)' if was_cached else ''}")  # fmt: skip
        out_moves = []
        for move in parsed.game.moves:
            ply = len(out_moves) + 1
            entry = {"ply": ply, "san": move.san, "uci": move.uci, "cached": cached[ply]}
            if ply in summaries:
                entry |= summaries[ply]
            out_moves.append(entry)
        answer = {
            "game": self.game_id(key),
            "game_key": key,
            "start_fen": parsed.game.start_fen,
            "headers": dict(parsed.game.headers),
            "warnings": list(read.warnings),
            "moves": out_moves,
            "budget_left": self._left(game),
        }
        if refused is not None:
            answer["refused"] = refused
        answer["next"] = NEXT_REFUSED if refused is not None else NEXT_OPENED
        return answer

    def _start_prewarm(self, game: Game) -> None:
        """Queue a held game for the prewarm, once a game a process: one daemon worker summarizes
        the queued games' cached plies in turn, what `game_overview` reads (`_summary`). Nothing
        is analysed: a ply not in the cache is skipped. Asked by `_hold` (`open_game`, or the first
        work tool on a game an earlier process opened, as the RX runner's) and again by each work
        tool's `game`.

        Only with the engine's build already made: this never starts or waits for the engine, so a
        tool that needs none (`facts`) is not delayed or failed by it (review N1); a later tool
        queues the game once one exists. The worker keys and records with that build and so never
        starts an engine, even after `close` (review F4). A game the game path refuses (over
        GAME_PATH_PLIES) is not queued. The queue holds the game's key and parsed moves, not its
        work state, and at most PREWARM_QUEUE games, the oldest dropped (review N2)."""

        if len(game.parsed.sans) > GAME_PATH_PLIES or self._prewarm_stop.is_set():
            return
        if game.key in self._prewarmed:  # read again under the guard below
            return
        built = self._build
        if built is None or built[0] is not self.slot.current():
            return
        with self._summary_guard:
            hold = self._hold_of.get(game.key)
            if game.key in self._prewarmed or hold is None:
                return
            self._prewarmed.add(game.key)
            self._summary_locks.setdefault(game.key, threading.Lock())  # the worker's, if busy
            self._prewarm_queue.append((game.key, game.parsed, built, hold))
            while len(self._prewarm_queue) > PREWARM_QUEUE:
                dropped = self._prewarm_queue.popleft()[0]
                self._prewarmed.discard(dropped)
                self._drop_lock(dropped)
            if self._prewarm_worker is None:
                self._prewarm_worker = threading.Thread(target=self._prewarm_loop, daemon=True,
                                                        name="prewarm")  # fmt: skip
                self._prewarm_worker.start()

    def _drop_lock(self, key: str) -> None:
        """Under `_summary_guard`: a game's lock goes once nothing may use it, neither its mark nor
        the worker (review N4, N5: one game never has two locks at once)."""

        if key not in self._prewarmed and self._prewarm_active != key:
            self._summary_locks.pop(key, None)

    def _prewarm_loop(self) -> None:
        while True:
            with self._summary_guard:
                if not self._prewarm_queue or self._prewarm_stop.is_set():
                    self._prewarm_worker = None
                    return
                key, parsed, built, hold = self._prewarm_queue.popleft()
                self._prewarm_active = key
            try:
                self._prewarm(Game(key, parsed), built, hold)
            finally:
                with self._summary_guard:
                    self._prewarm_active = None
                    self._drop_lock(key)

    def _prewarm(self, game: Game, built: tuple, hold: int) -> None:
        """`game` is the worker's own, with no work state: the held one is never touched. It runs
        for the hold it was queued for: evicted, or evicted and held again, it stops."""

        log = logging.getLogger(__name__)
        started = time.monotonic()
        done = 0
        try:
            for ply in range(1, len(game.parsed.sans) + 1):
                if self._prewarm_stop.is_set():
                    return
                if self._hold_of.get(game.key) != hold:  # evicted (§3.3; reviews F5, N5)
                    log.info("prewarm of %s dropped at ply %s: evicted", game.key[:8], ply)
                    return
                if self._summary(game, ply, built, self._prewarm_stop) is not None:
                    done += 1
        except Exception:  # a background convenience: `game_overview` does the same work itself
            log.exception("prewarming the summaries of %s stopped", game.key[:8])
            return
        log.info("prewarmed %s summaries of %s in %.1f s", done, game.key[:8],
                 time.monotonic() - started)  # fmt: skip

    # -- analyses (AG-D §3.1, §3.3) ---------------------------------------------------------

    def ply(self, game_id: str, ply: int, view: str = "digest") -> dict:
        _check_view(view)
        game = self.game(game_id)
        if not 1 <= ply <= len(game.parsed.sans):
            raise AgentError(f"the game has plies 1 to {len(game.parsed.sans)}, not {ply}")
        record, cached, analysis = self._analysed(game, game.parsed, ply)
        summary = _ply_summary(record)
        self.jobs.keep_summary(game.key, ply, summary)  # for the overview (AG6b)
        self._store_summary(self._key(game.parsed, ply)[0], summary)
        answer = record | {"cached": cached, "budget_left": self._left(game)}
        if view == "full":
            return answer
        self.read.setdefault(game.key, set()).add(ply)  # a digest read (AG6-D §7)
        path = tuple(game.parsed.uci[: ply - 1])
        board = (game_id, game, path, game.parsed.uci[ply - 1], True)
        return self._digest(answer, analysis, key=game.key, board=board)

    def judge_move(self, game_id: str, position: dict, move: str, view: str = "digest") -> dict:
        _check_view(view)
        game = self.game(game_id)
        path = self.path(game, position)
        board = self._board(game, path)
        uci = parse_move(board, move, len(path) + 1).uci()
        parsed = variation(game.parsed, [*path, uci])
        record, cached, analysis = self._analysed(game, parsed, len(path) + 1)
        played = game.parsed.uci[: len(path) + 1] == (*path, uci)
        answer = record | {"played": played, "cached": cached, "budget_left": self._left(game)}
        if view == "full":
            return answer
        return self._digest(answer, analysis, ("played",), board=(game_id, game, path, uci, False))

    def _digest(
        self,
        answer: dict,
        analysis,
        keep: tuple[str, ...] = (),
        key: str | None = None,
        board: tuple | None = None,
    ) -> dict:
        """AG6-D §3.2: the digest of a full answer, its unrendered claims' own sentences, then the
        session's fields, `next`, `board` (AG8-D §2) and the bound (§3.6). The board items served
        are kept per game and subject in canonical form (AG8-D §6.2)."""

        out = digest(answer, _glossary())  # MS-D §8: `proves`, no sentence of Calliope's
        for name in (*keep, "cached", "budget_left"):
            out[name] = answer[name]
        out["next"] = _next_digest(out)
        if key is not None and self.moments.get(key):  # a game's overview was served (AG6-D §7)
            out["next"] = self._next_moment(key)
        served = []
        if board is not None:
            game_id, game, path, uci, by_ply = board
            built = Board(self, game_id, game, path, uci, answer, out, by_ply)
            out["board"], served = built.build(analysis)
            _annotate(out, built.relations, answer)  # MS-D §5: a relation claim's relation, link
            self._derived_uses(game, out)
            out["budget_left"] = self._left(game)  # after the same reply's searches (review B3)
        try:  # MS-D §6 (review B4): one relation once, settled within the bound (MS-b B2)
            bound = bounded(out, built=out.get("board"))
        except DigestTooLarge as error:
            raise AgentError(str(error)) from error
        if board is not None:
            self._keep_board(game, (*path, uci), out["board"], bound["board"], served, bound)
        return bound

    def _derived_uses(self, game: Game, d: dict) -> None:
        """MS-D §9.2: each listed claim (and each group member under one), and each board item's
        `leads_to` claim, with `as`, the use the server stores for it when a sentence cites it
        without one."""

        from .propositions import Verifier

        verifier = Verifier(self, game)
        entries = [e for claim in d.get("claims", ()) for e in (claim, *claim.get("also", ()))]
        entries += [{"ref": c["leads_to"]["claim"], "into": c["leads_to"]}
                    for c in (d.get("board") or {}).get("changes", ())
                    if isinstance((c.get("leads_to") or {}).get("claim"), str)]  # fmt: skip
        for entry in entries:
            try:
                served = self.resolve(entry["ref"], game)
            except HandleError:
                continue
            use = verifier.derived_use(served.item, served.source)
            if use is not None:
                entry.get("into", entry)["as"] = use

    def _keep_board(self, game: Game, subject: tuple, built: dict, shown: dict, served: list,
                    digest: dict) -> None:  # fmt: skip
        """AG8-D §6.2: the items the digest shows, in its order, with their canonical forms; and
        whether the digest held a reason (a board item of part `reason`, or a SUPPORTED claim of
        part `reason`: BL-D §4, owner's review O2). `played_material` (a consequence) is kept after
        `same_reply`; the scene's items after the changes (ST-D §2.6). The `reason` flag was read
        only by the notes, which `commentary_check_v6` no longer gives (ST-D §6); it is kept."""

        def listed(board: dict) -> list:
            return [*board["changes"], *board.get("scene", ()),
                    *([board["same_reply"]] if "propositions" in board.get("same_reply", {})
                      else []),
                    *([board["played_material"]] if "played_material" in board else [])]  # fmt: skip

        items, kept_items = listed(built), listed(shown)
        kept = []
        for item, entry in zip(items, served, strict=True):
            if item in kept_items:
                kept.append(entry | {"index": kept_items.index(item)})
        reason = any(entry["part"] == "reason" for entry in kept) or any(
            c.get("part") == "reason" and c.get("status") == "supported"
            for c in digest.get("claims", ())
        )
        self.boards.setdefault(game.key, {})[subject] = {"items": kept, "reason": reason}

    def detail(self, game_id: str, ref: str) -> dict:
        """AG6-D §3.4: the one item a handle names, exactly as the full answer projects it."""

        game = self.game(game_id, hold=False)  # read-only: nothing is analysed or charged
        entry = self.resolve(ref, game)
        return {"ref": ref, "kind": entry.kind, "item": copy.deepcopy(entry.item)}

    def reasoning_digest(self) -> str:
        return self._engine_build()[2]

    def _engine_build(self):
        """The build and digest of the running engine. Known for the running port, they are read
        without the engine lock, so a cache read never waits for an analysis (review B3); made
        under it when the engine starts or has restarted (AG6-D §4.3)."""

        known = self._build
        if known is not None and known[0] is self.slot.current():
            return known
        with self.engine_lock:
            port = self.slot.port
            if self._build is None or self._build[0] is not port:
                build = Reasoner(FactEngine(engine=port)).build()
                self._build = (port, build, build_digest(build))
                if self.recorder is not None:  # RX2-D §3: once per engine start
                    self.recorder.build(port.identity.fingerprint(), self.profile.fingerprint(),
                                        self._build[2])  # fmt: skip
            return self._build

    def _identity(self):
        return self._engine_build()[0].identity

    def _key(self, parsed: ParsedGame, ply: int):
        port, build, digest = self._engine_build()
        expected_request = normalized_ply(parsed, ply, self.profile)
        key = PlyCache.key(expected_request, digest, port.identity, self.profile)
        return key, expected_request, build, digest

    def _cached(self, parsed: ParsedGame, ply: int) -> bool:
        key, *_ = self._key(parsed, ply)
        return all(p.exists() for p in self.cache.paths(key))

    def _load_or_analyse(self, parsed: ParsedGame, ply: int):
        key, expected_request, build, digest = self._key(parsed, ply)
        loaded = self.cache.get(key, expected_request, build)  # a read takes no engine lock
        if loaded is not None:
            return loaded, True, digest
        with self.engine_lock:  # check, analyse and write under one hold (AG6-D §4.3)
            return self._analyse_held(parsed, ply, key, expected_request, build, digest)

    def _analyse_held(self, parsed: ParsedGame, ply: int, key, expected_request, build, digest):
        loaded = self.cache.get(key, expected_request, build)  # a job may have written it
        if loaded is not None:
            return loaded, True, digest
        self.budget.admit_analysis(ply)  # charged as it is admitted
        refused = self.budget.meter.refused
        engine = list(self.slot.port.identity.fingerprint())
        try:
            analysis, rendered = analyse_ply(self.slot, parsed, ply, self.profile, engine,
                                             store=self.analysis_store,
                                             memo=self.position_records)  # fmt: skip
        except SearchBudgetExhausted as error:
            raise BudgetError(f"{error}: the analysis of ply {ply} was cut short and is not "
                              f"cached; left: {self.budget.left()}") from error  # fmt: skip
        except JobFailed as error:
            raise AgentError(str(error)) from error
        if self.budget.meter.refused != refused:  # defensive: a refusal the reasoner absorbed
            raise BudgetError(f"the analysis of ply {ply} was cut short and is not cached")
        try:
            loaded = self.cache.put(key, analysis, rendered, expected_request, build)
        except StoreFailed as error:
            raise AgentError(f"the analysis of ply {ply} could not be stored: {error}") from error
        return loaded, False, digest

    def _record(self, parsed: ParsedGame, ply: int, loaded, analysis: bool = True,
                identity=None) -> dict:  # fmt: skip
        return ply_record(parsed, ply, loaded,
                          identity if identity is not None else self._identity(), self.profile,
                          analysis=analysis)  # fmt: skip

    # -- the jobs' per-ply path (AG6-D §4) ---------------------------------------------------

    def _job_cached(self, job: Job, ply: int) -> bool:
        return self._cached(job.parsed, ply)

    def _job_ply(self, job: Job, ply: int) -> tuple[bool, dict]:
        """One ply of a job, in the worker's thread: the cache's pair, or an analysis through the
        job's slot (its meter) under the engine lock; and the ply's summary (AG6b §2). It touches
        no session state but the cache and the engine (§4.3)."""

        key, expected, build, _ = self._key(job.parsed, ply)
        loaded = self.cache.get(key, expected, build)
        cached = loaded is not None
        if loaded is None:
            with self.engine_lock:
                loaded = self.cache.get(key, expected, build)
                cached = loaded is not None
                if loaded is None:
                    self.jobs.charge()  # only an analysis is charged, never a hit (review N1)
                    engine = list(job.slot.port.identity.fingerprint())
                    analysis, rendered = analyse_ply(job.slot, job.parsed, ply, self.profile,
                                                     engine, store=self.analysis_store,
                                                     memo=self.position_records)  # fmt: skip
                    loaded = self.cache.put(key, analysis, rendered, expected, build)
        summary = _ply_summary(self._record(job.parsed, ply, loaded, analysis=False))
        self._store_summary(key, summary)  # a later process's overview reads it (A1)
        return cached, summary

    def _keep(self, analysis_id: str, projected: dict, analysis) -> tuple[dict, object]:
        self.analyses[analysis_id] = (projected, analysis)
        self.analyses.move_to_end(analysis_id)
        while len(self.analyses) > self.limits.max_analyses:
            self.analyses.popitem(last=False)
        return projected, analysis

    def analysis(self, game: Game, source: dict) -> tuple[dict, object]:
        """The projected and stored analysis of a handle's source: from the cache, or reloaded
        from the ply cache by its path and bundle digests (no engine); `HandleExpired` when the
        ply cache no longer holds those digests (AG4-D §3.3, review N1)."""

        analysis_id = source["analysis"]
        found = self.analyses.get(analysis_id)
        if found is not None:
            self.analyses.move_to_end(analysis_id)
            return found
        path = tuple(source["path"])
        parsed = game.parsed if game.parsed.uci[: len(path)] == path else variation(
            game.parsed, path)  # fmt: skip
        key, expected_request, build, _ = self._key(parsed, len(path))
        loaded = self.cache.get(key, expected_request, build)
        if loaded is None or (loaded.bundle.tree, loaded.bundle.graph) != (
                source["tree"], source["graph"]):  # fmt: skip
            raise HandleExpired(f"the analysis of {list(path)} is no longer in the cache; read "
                                "it again with ply or judge_move")  # fmt: skip
        record = self._record(parsed, len(path), loaded)
        return self._keep(analysis_id, record["analysis"], loaded.analysis)

    def _analysed(self, game: Game, parsed: ParsedGame, ply: int) -> tuple[dict, bool, object]:
        loaded, cached, digest = self._load_or_analyse(parsed, ply)
        record = self._record(parsed, ply, loaded)
        path = list(parsed.uci[:ply])
        analysis_id = f"{loaded.bundle.tree}:{loaded.bundle.graph}"
        self._keep(analysis_id, record["analysis"], loaded.analysis)
        source = {
            "kind": "analysis",
            "analysis": analysis_id,
            "path": path,
            "tree": loaded.bundle.tree,
            "graph": loaded.bundle.graph,
            "build": digest,
        }
        self._serve_analysis(game, record, source, loaded.analysis)
        return record, cached, loaded.analysis

    def _serve_analysis(self, game: Game, record: dict, source: dict, analysis_object) -> None:
        """Refs on the judgements, their search lines and the claims (§3.6). A judgement line gets
        its PV from the stored search (`by: engine`) and its depth; the subject's judgement its
        label."""

        analysis = record["analysis"]
        view = analysis_object.tree.view(analysis_object.rev)
        judgements = analysis_object.round_zero.judgements
        items = []
        for index, judgement in enumerate(analysis["judgements"]):
            subject = index == 0
            judgement["label"] = (record["label"] or {}).get("kind") if subject else None
            address = {"judgement": index, "move": judgement["move"]["uci"]}
            items.append(("j", source, address, judgement, judgement))
            found = judgements[index].search
            lines = {} if found is None else {x.rank: x for x in view.search(found.search_id).lines}
            fen = judgement["move"]["fen"]
            for line in (judgement["played"], judgement["best"], *judgement["alternatives"]):
                if line is None:
                    continue
                pv = lines[line["rank"]].pv if line["rank"] in lines else ()
                line["pv"] = _pv(fen, pv)
                line["depth"] = analysis["searches"][line["search"]]["depth"]
                address = {"judgement": index, "rank": line["rank"], "fen": fen}
                items.append(("s", source, address, line, line))
        items += [("c", source, {"claim": c["id"]}, c, c) for c in analysis["claims"]]
        self._serve(game, items)

    # -- commentary (AG-D §5, §8) ------------------------------------------------------------

    def _subject(self, game: Game, ply, position, move) -> tuple[str, ...]:
        if ply is not None:
            if not isinstance(ply, int) or not 1 <= ply <= len(game.parsed.uci):
                raise AgentError(f"the game has plies 1 to {len(game.parsed.uci)}, not {ply}")
            return game.parsed.uci[:ply]
        if position is None or move is None:
            raise AgentError("give the subject: `ply`, or `position` and `move`")
        path = self.path(game, position)
        return (*path, parse_move(self._board(game, path), move, len(path) + 1).uci())

    def submit_commentary(
        self,
        game_id: str,
        ply: int | None = None,
        position: dict | None = None,
        move: str | None = None,
        language: str = "ko",
        agent: dict | None = None,
        propositions: list | None = None,
        sentences: list | None = None,
        items: list | None = None,
    ) -> dict:
        """Verify every proposition (§4) and every sentence (§5.3); store an accepted commentary
        in the sidecar store (§8). One subject with its propositions and sentences, or `items`,
        each verified and stored on its own (AG6-D §5.2). A refusal lists every violation and
        stores nothing; an equal record already stored answers its id (F15)."""

        game = self.game(game_id)
        if items is None:
            outcome = self._commentary(game, ply, position, move, language, agent, propositions,
                                       sentences)  # fmt: skip
            self._note_submission([self._subject_record(game,
                {"ply": ply, "position": position, "move": move, "propositions": propositions,
                 "sentences": sentences}, outcome)])  # fmt: skip
            if outcome["outcome"] == "not_stored":
                raise AgentError(outcome["message"])
            answer = {"accepted": outcome["outcome"] != "refused"}
            answer |= {k: v for k, v in outcome.items() if k != "outcome"}
            if outcome["outcome"] == "duplicate":
                answer["duplicate"] = True
            return answer | {"next": _next_submitted([outcome])}
        if any(v is not None for v in (ply, position, move, propositions, sentences)):
            raise AgentError("give either `items`, or one subject (`ply`, or `position` and "
                             "`move`) with its propositions and sentences")  # fmt: skip
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
            raise AgentError(f"`items` is a list of 1 to {MAX_ITEMS} subjects")
        outcomes = []
        noted = []
        for index, item in enumerate(items):
            self._expanded = None
            if not isinstance(item, dict):
                problem = "an item is {ply | position and move, propositions, sentences}"
                refused = [{"rule": "item", "problem": problem}]
                outcome = {
                    "outcome": "refused",
                    "violations": violations_ko(refused) if language == "ko" else refused,
                }
            else:
                try:
                    outcome = self._commentary(game, item.get("ply"), item.get("position"),
                                               item.get("move"), language, agent,
                                               item.get("propositions"), item.get("sentences"))  # fmt: skip
                except AgentError as error:  # the item's subject
                    problem = {"rule": "subject", "problem": str(error)}
                    if language == "ko":  # AG8-D §7
                        problem |= {"problem": korean(str(error)), "problem_en": str(error)}
                    outcome = {"outcome": "refused", "violations": [problem]}
            outcomes.append({"index": index} | outcome)
            noted.append({"index": index} | self._subject_record(game,
                item if isinstance(item, dict) else {"item": item}, outcome))  # fmt: skip
        self._note_submission(noted)
        return {"items": outcomes, "next": _next_submitted(outcomes)}

    def _subject_record(self, game: Game, submitted: dict, outcome: dict) -> dict:
        """RX1-D §2 (review N5): what the agent sent, apart from what the server checked. The
        subject also as its path of UCI moves, and its ply when that path is the game's own line
        (review B3: `position` and `move` name a played ply too; a move not played has none)."""

        try:
            path = list(self._subject(game, submitted.get("ply"), submitted.get("position"),
                                      submitted.get("move")))  # fmt: skip
        except Exception:  # noqa: BLE001 - a subject that does not hold has no path
            path = None
        played = path is not None and path == list(game.parsed.uci[: len(path)])
        return {
            "subject": {k: submitted.get(k) for k in ("ply", "position", "move")},
            "path": path,
            "game_ply": len(path) if played else None,
            "submitted": {"propositions": submitted.get("propositions"),
                          "sentences": submitted.get("sentences")},
            "verified": self._expanded,
            "outcome": outcome.get("outcome"),
            "id": outcome.get("id"),
            "problems": outcome.get("violations", []),
        }  # fmt: skip

    def _note_submission(self, subjects: list[dict]) -> None:
        if self.recorder is not None:
            self.recorder.submission(subjects)
        self._expanded = None

    def _by_handle(self, game: Game, sentences: list) -> tuple[list, list, list]:
        """MS-D §9.1: each handle a sentence cites or states stands for the propositions the
        server builds for it, each with its own id (`<handle>:<part>`, review B1), built once.
        (the built propositions, the sentences with handles expanded, the problems)."""

        from .digest import PV_PLIES

        built: dict[str, list[dict]] = {}
        problems: list[dict] = []

        def expand(ref: str, index: int, field: str) -> list[str]:
            if ref not in built:
                try:
                    entry = self.resolve(ref, game)
                except HandleError as error:
                    problems.append({"sentence": index, "field": field, "problem": str(error)})
                    built[ref] = []
                    return []
                item, kind = entry.item, entry.kind
                if kind == "judgement":
                    out = [("judgement", {"kind": "judgement", "judgement": ref})]
                elif kind == "claim":
                    out = [("claim", {"kind": "claim", "claim": ref})]  # its use derived (§9.2)
                elif kind == "search_line":
                    out = [("score", {"kind": "engine_score", "line": ref,
                                      "move": item["move"]["uci"], "score": item["score"]})]  # fmt: skip
                    pv = [x["uci"] for x in item.get("pv") or []][:PV_PLIES]
                    if pv:  # a line without a PV: its score alone (review B8)
                        out.append(("line", {"kind": "engine_line", "line": ref, "moves": pv}))
                elif kind == "explored_line":
                    out = [("line", {"kind": "explored_line", "line": ref,
                                     "moves": list(entry.address["moves"])})]  # fmt: skip
                elif kind == "material":
                    out = [("material", {
                        "kind": "material",
                        "line": item["line"],
                        "from": item["from"],
                        "to": item["to"],
                        "side": item["side"],
                        "balance": item["balance"],
                        "refs": [ref],
                    })]
                elif kind == "board_item":
                    out = [(str(i), dict(p)) for i, p in enumerate(item["propositions"])]
                else:
                    problems.append({"sentence": index, "field": field, "problem":
                                     f"a {kind} handle is not cited by itself: write its "
                                     "proposition"})  # fmt: skip
                    built[ref] = []
                    return []
                built[ref] = [p | {"id": f"{ref}:{part}", "by_handle": ref} for part, p in out]
            return [p["id"] for p in built[ref]]

        out = []
        for index, sentence in enumerate(sentences):
            if not isinstance(sentence, dict):
                out.append(sentence)
                continue
            sentence = dict(sentence)
            for name in ("cites", "states"):
                values = sentence.get(name)
                if isinstance(values, list):
                    expanded = []
                    for value in values:
                        expanded += (expand(value, index, name) if is_handle(value)
                                     else [value])  # fmt: skip
                    sentence[name] = list(dict.fromkeys(expanded))
            out.append(sentence)
        return [p for ps in built.values() for p in ps], out, problems

    def _commentary(self, game: Game, ply, position, move, language, agent, propositions,
                    sentences) -> dict:  # fmt: skip
        """One subject's commentary: `{"outcome": accepted | duplicate | refused | not_stored,
        ...}` (AG6-D §5.2); a subject that does not hold raises `AgentError`."""

        from .build import agent_build
        from .propositions import Refused, Verifier
        from .sentences import check_sentences

        self._expanded = None
        subject = self._subject(game, ply, position, move)
        violations: list[dict] = []
        if not isinstance(agent, dict) or not isinstance(agent.get("name"), str):
            violations.append({"rule": "agent", "problem": "agent is {name, model?}"})
        if propositions is None:
            propositions = []
        if isinstance(propositions, list) and isinstance(sentences, list):
            for index, proposition in enumerate(propositions):  # MS-D §9.1: a colon is a handle's
                pid = proposition.get("id") if isinstance(proposition, dict) else None
                if isinstance(pid, str) and ":" in pid:
                    violations.append({"proposition": pid, "field": "id",
                                       "problem": "a proposition's id has no colon"})  # fmt: skip
                if isinstance(proposition, dict) and ("by_handle" in proposition
                                                      or "use_by" in proposition):  # fmt: skip
                    violations.append({"proposition": pid if pid is not None else index,
                                       "field": "by_handle", "problem": "by_handle and use_by "
                                       "are the server's"})  # fmt: skip
            built, sentences, problems = self._by_handle(game, sentences)
            propositions = [*propositions, *built]
            self._expanded = propositions  # RX1-D §2 (N5): as the check reads them
            violations += problems
        if not isinstance(propositions, list) or not propositions:
            violations.append({"rule": "propositions", "problem": "at least one proposition"})
            propositions = []
        elif len(propositions) > MAX_PROPOSITIONS:  # AG6-D §5.3
            violations.append({"rule": "size", "problem": f"at most {MAX_PROPOSITIONS} "
                               f"propositions in one commentary, not {len(propositions)}"})  # fmt: skip
            return {"outcome": "refused", "violations": violations_ko(violations)
                    if language == "ko" else violations}  # fmt: skip
        verifier = Verifier(self, game)
        verified: dict[str, dict] = {}
        allowed, proved = {}, {}  # proved: what a `b` handle's `proves` writes, S3 only (review B1)
        for index, proposition in enumerate(propositions):
            pid = proposition.get("id") if isinstance(proposition, dict) else None
            where = {"proposition": pid if pid is not None else index}
            built = isinstance(proposition, dict) and "by_handle" in proposition  # the server's
            if (not isinstance(pid, str) or not pid or pid in verified
                    or (len(pid) > MAX_PROPOSITION_ID and not built)):  # fmt: skip
                problem = f"a unique id of at most {MAX_PROPOSITION_ID} characters is required"
                violations.append(where | {"field": "id", "problem": problem})
                continue
            try:
                record, allows = verifier.verify(proposition)
            except Refused as error:
                violations.append(
                    where
                    | {
                        "kind": proposition.get("kind"),
                        "field": error.field,
                        "problem": error.problem,
                        "expected": error.expected,
                    }
                )
                continue
            if isinstance(proposition.get("by_handle"), str):  # MS-D §9.1
                record["by_handle"] = proposition["by_handle"]
                extra = self.board_tokens.get(game.key, {}).get(proposition["by_handle"])
                if extra is not None and pid.endswith(":0"):  # a board item's `proves` (I5)
                    proved[pid] = extra
            verified[pid], allowed[pid] = record, allows
        judged = [r for r in verified.values() if r["kind"] == "judgement"
                  and _subject_judgement(r, subject)]  # fmt: skip
        if not judged:
            violations.append(
                {
                    "rule": "subject",
                    "problem": "a judgement proposition citing "
                    "the subject's own judgement (ply or judge_move) is required",
                }
            )
        kinds = {pid: record["kind"] for pid, record in verified.items()}
        violations += check_sentences(language, sentences, allowed, kinds, proved)
        if violations:
            if language == "ko":  # AG8-D §7
                violations = violations_ko(violations)
            return {"outcome": "refused", "violations": violations}
        source = judged[0]["judged"]["source"]
        served = self.boards.get(game.key, {}).get(subject)
        stated = [_stated(s.get("states") or [], verified, served)[0] for s in sentences]
        cited = [_stated(s["cites"], verified, served)[1] for s in sentences]  # CV4-D §2
        stored = []
        for sentence, items in zip(sentences, stated, strict=True):
            entry = {"text": sentence["text"], "class": sentence["class"],
                     "cites": sentence["cites"],
                     "by_agent": any(verified[c]["by_agent"] for c in sentence["cites"])}  # fmt: skip
            if sentence.get("states"):
                entry["states"] = list(sentence["states"])
                entry["states_items"] = items
            if sentence["class"] == "sourced" and sentence.get("kind") in SENTENCE_KINDS:
                entry["kind"] = sentence["kind"]  # rev. 24: fact or inference (an interpretation has none)
            stored.append(entry)
        notes = _notes(sentences, cited, served)
        digest = self.reasoning_digest()
        record = {
            "game_key": game.key,
            "subject": {"path": list(subject), "ply": len(subject),
                        "played": game.parsed.uci[: len(subject)] == subject},
            "bundle": {"tree": source["tree"], "graph": source["graph"]},
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "language": language,
            "agent": {k: agent[k] for k in ("name", "model") if k in agent},
            "level": "SOURCE_VERIFIED",
            "check": CHECK,
            "propositions": list(verified.values()),
            "sentences": stored,
            "agent_build": agent_build(digest),
            "reasoning_build": digest,
        }  # fmt: skip
        board = board_size(record, game.parsed.game.start_fen)
        if board > MAX_BOARD_BYTES:  # AG6-D §5.3
            problem = (f"the commentary would carry {board} bytes on the board, over "
                       f"{MAX_BOARD_BYTES}")  # fmt: skip
            refused = [{"rule": "size", "problem": problem}]
            return {"outcome": "refused", "violations": violations_ko(refused)
                    if language == "ko" else refused}  # fmt: skip
        counts = {"level": "SOURCE_VERIFIED", "propositions": len(verified),
                  "sentences": len(stored)}  # fmt: skip
        if notes:
            counts["notes"] = notes  # AG8-D §6.4: accepted, with what a better commentary does
        key = _content_key(record)
        for held in self.store.for_subject(game.key, subject):  # AG6-D F15
            if _content_key(held) == key:
                return {"outcome": "duplicate", "id": held["id"]} | counts
        try:
            commentary_id = self.store.write(record)
        except (OSError, StoreFailed) as error:
            return {"outcome": "not_stored",
                    "message": f"the commentary was verified but not stored: {error}"}  # fmt: skip
        return {"outcome": "accepted", "id": commentary_id} | counts

    def commentary(
        self, game_id: str, ply: int | None = None, position: dict | None = None,
        move: str | None = None,
    ) -> dict:  # fmt: skip
        """The accepted commentaries of a subject, newest first; `stale` against the analysis the
        ply cache holds now (None when it holds none)."""

        game = self.game(game_id, hold=False)  # read-only (G6)
        subject = self._subject(game, ply, position, move)
        parsed = game.parsed if game.parsed.uci[: len(subject)] == subject else variation(
            game.parsed, subject)  # fmt: skip
        key, *_ = self._key(parsed, len(subject))
        files = self.cache.paths(key)
        current = None  # the graph's digest: the tree file's bytes may differ (PF-D §12)
        if all(f.exists() for f in files):
            current = hashlib.sha256(files[1].read_bytes()).hexdigest()
        out = []
        for record in self.store.for_subject(game.key, subject):
            held = record["bundle"]["graph"]
            out.append(record | {"stale": None if current is None else held != current})
        return {"subject": {"path": list(subject), "ply": len(subject)}, "commentaries": out}

    # -- the App's document (AG3-D D10) -----------------------------------------------------

    def show_game(self, game_id: str, plies: str | None = None) -> tuple[dict, str]:
        """AG6-D §6: the board's `calliope_view_v1` — the whole game's moves, every ply's state and
        the job, with a `calliope_result_v1` of the analysed plies of the asked range (or none) and
        their newest current commentary, bounded in bytes; and a short Korean text of it. Nothing
        is analysed or charged."""

        game = self.game(game_id, hold=False)  # read-only (G6)
        parsed = game.parsed
        count = len(parsed.sans)
        _check_game_path(count)
        wanted = self._range(plies, count, SHOW_LIMIT, "show_game")
        pending, failed = self.jobs.pending(game.key), self.jobs.failed(game.key)
        # analysed as the overview says it, for every ply of the game, not only the asked range
        # (review B8): a summary of the files there now, else a pair that loads
        analysed = {p for p in range(1, count + 1) if self._summary(game, p) is not None}
        states = []
        for p in range(1, count + 1):
            state = ("analysed" if p in analysed else "pending" if p in pending else
                     "failed" if p in failed else "none")  # fmt: skip
            states.append({"ply": p, "state": state})
        headed = replace(parsed.game, headers=_capped_headers(parsed.game.headers))
        kept = self.cache.kept_keys()
        order = sorted(
            (p for p in wanted if p in analysed),
            key=lambda p: (self._key(parsed, p)[0] not in kept, p),
        )  # kept first (AG6b)
        loaded = {}
        for p in order:
            key, expected_request, build, _ = self._key(parsed, p)
            pair = self.cache.get(key, expected_request, build)
            if pair is not None:
                loaded[p] = PlyInput(p, pair.analysis, pair.rendered, pair.bundle)
            else:  # files that do not load are a miss (AS-D §4): not analysed
                states[p - 1]["state"] = "none"
        omitted = {"records": [], "commentary": []}
        result = self._view_result(game, headed, loaded, omitted)
        view = {
            "schema": "calliope_view_v1",
            "game": {"start_fen": headed.start_fen,
                     "moves": [{"san": m.san, "uci": m.uci} for m in headed.moves],
                     "headers": dict(headed.headers)},
            "result": result,
            "plies": states,
            "job": self.jobs.snapshot(game.key),
            "omitted": omitted,
        }  # fmt: skip
        for entry in states:
            if entry["ply"] in omitted["records"]:
                entry["omitted"] = "record"
            elif entry["ply"] in omitted["commentary"]:
                entry["omitted"] = "commentary"
        size = len(_compact(view).encode("utf-8"))
        if size > VIEW_LIMIT:  # the constructions above exclude it: a fault, never a cut document
            raise AgentError(f"the board's document exceeds its size bound ({size} > {VIEW_LIMIT})")
        return view, _view_text(game_id, view, wanted, count)

    def _view_result(self, game: Game, headed, loaded: dict, omitted: dict) -> dict | None:
        """The result of the range within the byte bound (AG6-D §6.2): a record over its own bound
        is left out; then commentary goes, the plies that are not moments first, each from the end;
        then records, from the end. What goes is named in `omitted`."""

        records = self.store.for_game(game.key)
        played = list(game.parsed.uci)
        moments = set(self.moments.get(game.key, ()))
        inputs = [loaded[p] for p in sorted(loaded)]
        identity = self._identity()

        def build(chosen, without):
            if not chosen:
                return None
            document = game_result(headed, EngineRun(identity, self.profile), chosen)
            combined = with_commentary(document, records, played)
            for ply in combined["plies"]:
                if ply["ply"] in without:
                    ply.pop("ai_commentary", None)
            return combined

        result = build(inputs, set())
        if result is None:
            return None
        for ply in result["plies"]:  # one record, or one commentary, over its own bound
            commentary = ply.get("ai_commentary")
            if commentary is not None and len(_compact(commentary).encode()) > RECORD_LIMIT:
                omitted["commentary"].append(ply["ply"])
            bare = {k: v for k, v in ply.items() if k != "ai_commentary"}
            if len(_compact(bare).encode()) > RECORD_LIMIT:
                omitted["records"].append(ply["ply"])
        inputs = [i for i in inputs if i.ply not in omitted["records"]]
        without = set(omitted["commentary"])
        result = build(inputs, without)
        budget = VIEW_LIMIT - 64 * 1024  # the moves, the states and the job: under 64 KiB (§6.2)
        with_ai = [p["ply"] for p in result["plies"] if "ai_commentary" in p] if result else []
        drop = [p for p in reversed(with_ai) if p not in moments] + \
            [p for p in reversed(with_ai) if p in moments]  # fmt: skip
        # what each leaves behind when it goes, so one build follows a run of drops, not each one
        by_ply = {p["ply"]: p for p in result["plies"]} if result else {}
        saves = {p: len(_compact(by_ply[p]["ai_commentary"]).encode()) + 18 for p in with_ai}
        while result is not None and (size := len(_compact(result).encode())) > budget and drop:
            while drop and size > budget:
                ply = drop.pop(0)
                without.add(ply)
                omitted["commentary"].append(ply)
                size -= saves[ply]
            result = build(inputs, without)
        while result is not None and (size := len(_compact(result).encode())) > budget and inputs:
            by_ply = {p["ply"]: p for p in result["plies"]}
            while inputs and size > budget:
                ply = inputs.pop().ply
                omitted["records"].append(ply)
                size -= len(_compact(by_ply[ply]).encode()) + 1
            result = build(inputs, without)
        omitted["records"].sort()
        omitted["commentary"].sort()
        return result

    def _range(self, plies: str | None, count: int, limit: int, tool: str) -> range:
        """An asked range of at most `limit` plies; by default the first `limit` (AG6-D §3.3)."""

        if not plies:
            return range(1, min(count, limit) + 1)
        try:
            wanted = plies_range(plies, count)
        except InputError as error:
            raise AgentError(str(error)) from error
        if not wanted or wanted.start < 1:
            raise AgentError(f"the ply range {plies!r} is outside the game's {count} plies")
        if len(wanted) > limit:
            raise AgentError(f"{tool}는 한 번에 {limit}수까지 다룹니다: plies에 {limit}수 이하의 "
                             f"범위를 주세요 (요청 {len(wanted)}수)")  # fmt: skip
        return wanted

    # -- the game path (AG6-D §3.3, §4) --------------------------------------------------------

    def analyze_start(self, game_id: str, plies: str | None = None, cancel: bool = False) -> str:
        """Start the game's job, answer the one it has, or cancel it (AG6-D §4.1); the game key."""

        from .jobs import JobRefused

        game = self.game(game_id)
        count = len(game.parsed.sans)
        _check_game_path(count)
        if cancel:
            self.jobs.cancel(game.key)
            return game.key
        wanted = (
            range(1, count + 1) if not plies else self._range(plies, count, count, "analyze_game")
        )
        try:
            self.jobs.start(game.key, game_id, game.parsed, wanted)
        except JobRefused as error:
            raise AgentError(str(error)) from error
        return game.key

    def analyze_wait(self, key: str, seconds: float, on_progress=None) -> None:
        """AG6-D §4.1: the wait, holding no lock of the session's."""

        self.jobs.wait(key, seconds, on_progress)

    def analyze_answer(self, game_id: str) -> dict:
        game = self.game(game_id, hold=False)
        job = self.jobs.snapshot(game.key)
        return {"game": game_id, "job": job, "next": _next_job(job)}

    def analyze_game(self, game_id: str, plies: str | None = None, wait_seconds: float = 0,
                     cancel: bool = False, on_progress=None) -> dict:  # fmt: skip
        """`analyze_game` in one call (the server splits it so that its wait holds no lock)."""

        key = self.analyze_start(game_id, plies, cancel)
        if wait_seconds and not cancel:
            self.analyze_wait(key, wait_seconds, on_progress)
        return self.analyze_answer(game_id)

    def rx_moments(self, game_id: str) -> dict:
        """RX0-D §3.1, RX1-D §3: the fixed moments of a game whose every ply is analysed; not an
        MCP tool. Nothing is analysed or charged."""

        game = self.game(game_id, hold=False)
        count = len(game.parsed.sans)
        summaries = {p: s for p in range(1, count + 1)
                     if (s := self._summary(game, p)) is not None}  # fmt: skip
        missing = [p for p in range(1, count + 1) if p not in summaries]
        if missing:
            raise AgentError(f"{len(missing)} plies are not analysed (first: {missing[0]}); "
                             "analyse the whole game first")  # fmt: skip
        return rx_moments(summaries) | {"plies": count}

    def game_overview(self, game_id: str, plies: str | None = None) -> dict:
        """AG6-D §3.3: one line per ply of the asked range and the whole game's moments, from the
        jobs' summaries and the cache; nothing is analysed or charged."""

        game = self.game(game_id, hold=False)
        count = len(game.parsed.sans)
        _check_game_path(count)
        wanted = self._range(plies, count, LINES_LIMIT, "game_overview")
        summaries = {p: s for p in range(1, count + 1)
                     if (s := self._summary(game, p)) is not None}  # fmt: skip
        moments = _moments(summaries)
        self.moments[game.key] = [m["ply"] for m in moments]
        glossary = _glossary()
        lines = []
        names: dict[str, dict] = {"grades": {}, "labels": {}}  # TO-D §4: the Korean names once
        for p in wanted:
            s = summaries.get(p)
            if s is None:
                lines.append({"ply": p, "move": _numbered_move(game.parsed, p), "analysed": False})
                continue
            line = {"ply": p, "move": s["move"], "grade": s["grade"],
                    "score": s["score"], "loss": s["loss"]}  # fmt: skip
            if s["grade"]:
                names["grades"][s["grade"]] = glossary["grades"].get(s["grade"])
            if s["label"]:
                line["label"] = s["label"]
                names["labels"][s["label"]] = glossary["labels"].get(s["label"])
            if s["best_move"] and s["best_move"] != s["san"]:  # compared bare (PW-D §2, review B3)
                line["best_move"] = _numbered_move(game.parsed, p, s["best_move"])
            lines.append(line)
        answer = {
            "game": game_id,
            "headers": _capped_headers(game.parsed.game.headers),
            "warnings": [w[:300] for w in game.parsed.warnings if w.startswith("graded with")][:5],
            "plies": count,
            "analysed": len(summaries),
            "lines_range": _ranges(list(wanted)),
            "names": names,
            "lines": lines,
            "moments": moments,
            "job": self.jobs.snapshot(game.key),
        }
        if count > LINES_LIMIT:
            answer["ranges"] = [_ranges(list(range(a, min(a + LINES_LIMIT, count + 1))))
                                for a in range(1, count + 1, LINES_LIMIT)]  # fmt: skip
        answer["next"] = self._next_moment(game.key)
        return _bounded_overview(answer, {m["ply"] for m in moments})

    def _summary(self, game: Game, ply: int, built: tuple | None = None,
                 stop: threading.Event | None = None) -> dict | None:  # fmt: skip
        """A ply's summary: one kept by a job or a digest while the cache's files are still the
        ones it was made from (review B2), else one persisted beside the pair of those files by
        the same source (A1, `_stored_summary`), else read from the cache (a replay when the pair
        is not kept, whose summary is then persisted), else None (not analysed). The prewarm
        passes the engine build it took (`built`: the key and the record are made with it, no
        engine is started) and its `stop`, checked before a replay."""

        port, build, digest = built if built is not None else self._engine_build()
        expected_request = normalized_ply(game.parsed, ply, self.profile)
        key = PlyCache.key(expected_request, digest, port.identity, self.profile)
        digests = self.cache.file_digests(key)
        if digests is None:
            return None
        found = self.jobs.summary(game.key, ply)
        if found is not None and tuple(found["bundle"]) == digests:
            return found
        found = self._stored_summary(game, ply, key, digests)
        if found is not None:
            return found
        with self._summary_guard:  # a lock only for a game the prewarm may be on (review N4)
            lock = self._summary_locks.get(game.key)
        if lock is None:
            return self._replay_summary(game, ply, key, expected_request, build, port.identity)
        with lock:  # the prewarm and `game_overview` never replay one ply twice
            # read again: the files may have been replaced while this waited (review F3)
            digests = self.cache.file_digests(key)
            if digests is None:
                return None
            found = self.jobs.summary(game.key, ply)
            if found is not None and tuple(found["bundle"]) == digests:
                return found
            found = self._stored_summary(game, ply, key, digests)  # another process's, meanwhile
            if found is not None:
                return found
            if stop is not None and stop.is_set():
                return None
            return self._replay_summary(game, ply, key, expected_request, build, port.identity)

    def _replay_summary(self, game: Game, ply: int, key, expected_request, build,
                        identity) -> dict | None:  # fmt: skip
        loaded = self.cache.get(key, expected_request, build)
        if loaded is None:
            return None
        record = self._record(game.parsed, ply, loaded, analysis=False, identity=identity)
        summary = _ply_summary(record)
        self.jobs.keep_summary(game.key, ply, summary)
        self._store_summary(key, summary)
        return summary

    def _stored_summary(self, game: Game, ply: int, key: str,
                        digests: tuple[str, str]) -> dict | None:  # fmt: skip
        """A1: the summary persisted beside the pair, when it was made by this source
        (`summary_stamp`) of the files whose digests are `digests` (read just before), for this
        ply and move; kept as a job's is. None otherwise: the caller replays, which writes it
        again. A ply's summary is a function of its pair's bytes and the code that reads them:
        the key names the request, build, engine and profile, the digests the bytes."""

        stamp = summary_stamp()
        if stamp is None:
            return None
        found = self.cache.stored_summary(key, stamp, digests)
        if (
            found is None
            or found.get("ply") != ply
            or found.get("san") != game.parsed.sans[ply - 1]
            or found.get("bundle") != list(digests)
        ):
            return None
        self.jobs.keep_summary(game.key, ply, found)
        return found

    def _store_summary(self, key: str, summary: dict) -> None:
        """A1: persist a ply's summary beside its pair, of the files it was made from (its
        `bundle`); a file already holding it is left as it is. A write that fails (a read-only
        cache) is logged once and costs only the replay it would have saved."""

        stamp = summary_stamp()
        if stamp is None:
            return
        digests = tuple(summary["bundle"])
        if self.cache.stored_summary(key, stamp, digests) == summary:
            return
        try:
            self.cache.store_summary(key, stamp, digests, summary)
        except OSError as error:
            if not self._summary_store_failed:
                self._summary_store_failed = True
                logging.getLogger(__name__).warning(
                    "a ply's summary cannot be persisted (%s); later ones are not reported", error
                )

    def _next_moment(self, key: str) -> str:
        moments = self.moments.get(key)
        if not moments:
            return "해설할 수를 골라 ply로 요약판을 읽으세요."
        unread = [p for p in moments if p not in self.read.get(key, set())]
        if unread:
            return (f"중요한 장면 {', '.join(map(str, moments))}을 차례로 ply로 읽으세요: 다음은 "
                    f"ply {unread[0]}입니다. 모든 장면을 읽은 뒤에 해설을 씁니다.")  # fmt: skip
        return _NEXT_SUBMIT_ITEMS

    # -- positions and the facts tree (AG-D §3.2, §3.4) --------------------------------------

    def path(self, game: Game, position: dict) -> tuple[str, ...]:
        """The canonical UCI path from the game's root to a position argument."""

        parsed = game.parsed
        if not isinstance(position, dict):
            raise AgentError(
                "a position is {'ply': n, 'at': 'before'|'after'} or {'from_root': [...]}"
            )
        if "from_root" in position:
            moves = position["from_root"]
            if not isinstance(moves, list) or not all(isinstance(m, str) for m in moves):
                raise AgentError("from_root is a list of moves")
            board = chess.Board(parsed.game.start_fen)
            out = []
            for ply, text in enumerate(moves, start=1):
                move = parse_move(board, text, ply)
                out.append(move.uci())
                board.push(move)
            return tuple(out)
        ply, at = position.get("ply"), position.get("at", "after")
        if (
            not isinstance(ply, int)
            or isinstance(ply, bool)
            or not 1 <= ply <= len(parsed.uci)
            or at not in ("before", "after")
        ):
            raise AgentError(f"no position {position!r} in a game of {len(parsed.uci)} plies")
        return parsed.uci[: ply if at == "after" else ply - 1]

    def _board(self, game: Game, path) -> chess.Board:
        board = chess.Board(game.parsed.game.start_fen)
        for uci in path:
            board.push_uci(uci)
        return board

    def _facts_tree(self, game: Game):
        if game.facts is None:
            self._room(game, nodes=1, tree=True)
            game.facts = self.facts_engine.open(OpenRequest(root=game.parsed.root, engine=None))
            game.facts_nodes = 1
        return game.facts

    def _node(self, game: Game, path) -> tuple[object, list]:
        """The facts tree's view and the nodes from the root along `path`, extended as needed."""

        tree = self._facts_tree(game)
        view = tree.view()
        nodes = [view.root]
        for i, uci in enumerate(path):
            child = view.child(nodes[-1], uci)
            if child is None:
                rest = tuple(path[i:])
                self._room(game, nodes=len(rest), tree=True)
                game.lines += 1
                label = f"p-{game.lines}"  # a new label each time (AG-D §3.4)
                line = InputLine(label, rest, start=nodes[-1])
                try:
                    self.facts_engine.extend(tree, ExtendRequest((line,), EXPLORED, NONE))
                except FactEngineError as error:
                    raise AgentError(f"the facts tree refuses the path: {error}") from error
                game.facts_nodes += len(rest)
                view = tree.view()
                for step in rest:
                    nodes.append(view.child(nodes[-1], step))
                return view, nodes
            nodes.append(child)
        return view, nodes

    def _raw_records(self, game: Game, node, families) -> tuple[object, dict]:
        """The facts tree's view and the raw records of `families` at `node`, ensured."""

        tree = self._facts_tree(game)
        if families:
            try:
                self.facts_engine.ensure(tree, EnsureRequest((node,), tuple(families)))
            except FactEngineError as error:
                raise AgentError(f"the facts tree refuses the records: {error}") from error
        view = tree.view()
        return view, {name: view.fact(name, node) for name in families}

    def _records(self, game: Game, view, node, families) -> tuple[object, dict]:
        tree = game.facts
        known = view.families()
        for name in families:
            if name not in known:
                raise AgentError(f"no fact family {name!r}; families: {sorted(known)}")
            if known[name][1].value == "span":
                raise AgentError(f"{name} is a span family; read it along a line with explore")
        try:
            self.facts_engine.ensure(tree, EnsureRequest((node,), tuple(families)))
        except FactEngineError as error:
            raise AgentError(f"the facts tree refuses the records: {error}") from error
        view = tree.view()
        frame = view.node(node)
        out = {}
        for name in families:
            if frame.parent is None and known[name][1].value == "edge":
                out[name] = {"sentinel": "no_edge", "reason": "the game's start has no move"}
                continue
            out[name] = project(view.fact(name, node), frame)
            if name == "pieces" and isinstance(out[name], dict):
                for entry in out[name]["pieces"]:  # by square: the identity from the frame (§3.7)
                    piece = frame.piece_at(entry["square"])
                    if piece is not None:
                        entry["identity"] = identity(piece, frame)
        return view, out

    def _position(self, game: Game, view, node, path) -> dict:
        frame = view.node(node)
        return {"from_root": list(path), "fen": frame.fen, "ply": len(path),
                "side_to_move": frame.side_to_move.value}  # fmt: skip

    def _verify_board_items(
        self, game: Game, candidates: list[tuple[str, dict, dict, list[dict]]]
    ) -> list[tuple[str, dict, dict, dict]]:
        """Verify atomic board/fact propositions before serving `b` handles."""

        from .propositions import Refused, Verifier

        verifier = Verifier(self, game)
        out = []
        for label, source, base_item, props in candidates:
            verified_records = []
            verified_props = []
            for prop in props:
                try:
                    record, _ = verifier.verify(prop | {"id": "x"})
                except Refused:
                    continue
                verified_records.append(canonical_record(record))
                verified_props.append(prop)
            if verified_records:
                address = {"propositions": verified_records}
                item = base_item | {"propositions": verified_props}
                out.append((label, source, address, item))
        return out

    def _serve_material(
        self,
        game: Game,
        x_ref: str,
        base: tuple[str, ...],
        moves: list[str],
        by: str,
        book: dict,
        target: dict,
    ) -> str | None:
        """Issue per-side `m` handles for a line's `0..len(moves)` material ledger."""

        if not moves or not isinstance(book, dict) or not book.get("plies"):
            return None
        raw_first = book["plies"][0].get("side")
        first_side = raw_first if raw_first in ("white", "black") else "white"
        other_side = "black" if first_side == "white" else "white"
        net = book.get("net") or {}
        sides = [
            (s, net.get(s))
            for s in (first_side, other_side)
            if isinstance(net.get(s), int) and not isinstance(net.get(s), bool)
        ]
        if not sides:
            return None
        try:
            source = self.handles.resolve(x_ref, game.key).source
        except HandleError:
            source = {"kind": "facts_tree"}
        origins = [p.get("source") for p in book["plies"][: len(moves)]]
        serve_args = []
        side_targets: list[tuple[str, dict]] = []
        for idx, (side, balance) in enumerate(sides):
            slot = target if idx == 0 else {}
            address = {
                "from": list(base),
                "moves": list(moves),
                "by": by,
                "start": 0,
                "end": len(moves),
                "side": side,
                "origins": origins,
            }
            item = {
                "line": x_ref,
                "from": 0,
                "to": len(moves),
                "side": side,
                "balance": balance,
                "ledger": book,
            }
            serve_args.append(("m", source, address, item, slot))
            side_targets.append((side, slot))
        if not self._serve_optional(game, serve_args):
            return None
        side_refs = {s: slot["ref"] for s, slot in side_targets if isinstance(slot.get("ref"), str)}
        if side_refs:
            target["side_refs"] = side_refs
        return target.get("ref")

    def _serve_square_items(
        self,
        game: Game,
        tree_view,
        node,
        path: tuple[str, ...],
        entries: list[dict],
        pieces: list[dict],
    ) -> None:
        """Issue atomic citable `b` handles on non-empty `squares()` entries."""

        by_square = {e["square"]: e for e in pieces if isinstance(e, dict) and "square" in e}
        pos = {"from_root": list(path)}
        source = {"kind": "facts_tree", "rev": tree_view.rev, "subject": list(path)}
        exchange_raw = tree_view.fact("exchange", node)
        ex_pieces = exchange_raw.pieces if isinstance(exchange_raw, ExchangeFacts) else ()
        candidates = []
        targets: list[dict] = []
        for entry in entries:
            if entry.get("piece") is None:
                continue
            q = entry["square"]
            raw = by_square.get(q)
            if raw is None:
                continue
            props = []
            for attacker in raw.get("attackers") or []:
                if isinstance(attacker, dict) and isinstance(attacker.get("square"), str):
                    props.append(
                        {
                            "kind": "attack",
                            "position": pos,
                            "attacker": attacker["square"],
                            "target": q,
                        }
                    )
            for defender in raw.get("defenders") or []:
                if isinstance(defender, dict) and isinstance(defender.get("square"), str):
                    props.append(
                        {
                            "kind": "defence",
                            "position": pos,
                            "defender": defender["square"],
                            "defended": q,
                        }
                    )
            pin = raw.get("absolutely_pinned")
            if isinstance(pin, dict) and isinstance(pin.get("pinner"), str):
                props.append(
                    {"kind": "pin", "position": pos, "pinned": q, "pinner": pin["pinner"]}
                )
            if raw.get("piece_type") != "king" and ex_pieces:
                piece_id = tree_view.node(node).piece_at(q)
                state = exposed_v1(tree_view, piece_id, node) if piece_id is not None else None
                ex_entry = next((e for e in ex_pieces if e.square == q), None)
                if state is not None and ex_entry is not None:
                    gain = (
                        "IN_CHECK"
                        if isinstance(ex_entry.gain, NotApplicable)
                        else (ex_entry.gain.value if isinstance(ex_entry.gain, Defined) else None)
                    )
                    props.append(
                        {
                            "kind": "exposed",
                            "position": pos,
                            "piece": q,
                            "exposed": state.value,
                            "gain": gain,
                        }
                    )
            if props:
                atomic_entry = {
                    k: v for k, v in copy.deepcopy(entry).items() if k != "changed_by_move"
                }
                candidates.append(
                    (
                        q,
                        source,
                        {"square": q, "piece": entry["piece"], "entry": atomic_entry},
                        props,
                    )
                )
                targets.append(entry)
        verified = self._verify_board_items(game, candidates)
        by_label = {label: item_tuple for label, *item_tuple in verified}
        serve_args = []
        for cand, target in zip(candidates, targets, strict=True):
            label = cand[0]
            if label in by_label:
                src, address, item = by_label[label]
                serve_args.append(("b", src, address, item, target))
        if serve_args:
            self._serve_optional(game, serve_args)

    def _serve_fact_items(
        self, game: Game, tree_view, node, path: tuple[str, ...], records: dict
    ) -> list[dict]:
        """Issue atomic citable `b` handles for non-piece families returned by `facts()`."""

        from .propositions import PATTERNS, PAWN_FLAGS, _participant

        pos = {"from_root": list(path)}
        source = {"kind": "facts_tree", "rev": tree_view.rev, "subject": list(path)}
        candidates: list[tuple[str, dict, dict, list[dict]]] = []

        if isinstance(records.get("status"), dict):
            status = records["status"]
            checkers = sorted(
                s if isinstance(s, str) else s["square"]
                for s in (status.get("checkers") or [])
                if isinstance(s, str) or (isinstance(s, dict) and isinstance(s.get("square"), str))
            )
            props = [{"kind": "check", "position": pos, "checkers": checkers}]
            if isinstance(status.get("legal_moves"), list):
                props.append(
                    {
                        "kind": "legal_moves",
                        "position": pos,
                        "count": len(status["legal_moves"]),
                    }
                )
            candidates.append(("status", source, {"label": "status"}, props))

        if isinstance(records.get("exchange"), dict):
            ex_raw = tree_view.fact("exchange", node)
            if isinstance(ex_raw, ExchangeFacts):
                for ex_entry in ex_raw.pieces:
                    if not (isinstance(ex_entry.gain, Defined) and ex_entry.gain.value > 0):
                        continue
                    q = ex_entry.square
                    piece_id = tree_view.node(node).piece_at(q)
                    state = exposed_v1(tree_view, piece_id, node) if piece_id is not None else None
                    if state is None:
                        continue
                    label = f"exposed:{q}"
                    candidates.append(
                        (
                            label,
                            source,
                            {"label": label},
                            [
                                {
                                    "kind": "exposed",
                                    "position": pos,
                                    "piece": q,
                                    "exposed": state.value,
                                    "gain": ex_entry.gain.value,
                                }
                            ],
                        )
                    )

        if isinstance(records.get("pawns"), dict):
            pawns_rec = records["pawns"]
            for pw in pawns_rec.get("pawns") or []:
                if not isinstance(pw, dict) or not isinstance(pw.get("square"), str):
                    continue
                for flag in PAWN_FLAGS:
                    if pw.get(flag) is True:
                        label = f"pawn:{pw['square']}:{flag}"
                        candidates.append(
                            (
                                label,
                                source,
                                {"label": label},
                                [
                                    {
                                        "kind": "pawn",
                                        "position": pos,
                                        "square": pw["square"],
                                        "flag": flag,
                                        "value": True,
                                    }
                                ],
                            )
                        )
            for fl in pawns_rec.get("files") or []:
                if not isinstance(fl, dict) or fl.get("state") not in (
                    "open",
                    "semi_open_white",
                    "semi_open_black",
                ):
                    continue
                label = f"file:{fl['file']}:{fl['state']}"
                candidates.append(
                    (
                        label,
                        source,
                        {"label": label},
                        [
                            {
                                "kind": "file",
                                "position": pos,
                                "file": fl["file"],
                                "state": fl["state"],
                            }
                        ],
                    )
                )

        if isinstance(records.get("patterns"), dict):
            pat_raw = tree_view.fact("patterns", node)
            if pat_raw is not None:
                for pname, fields in PATTERNS.items():
                    for elem in getattr(pat_raw, pname, ()) or ():
                        participants = {
                            k: _participant(getattr(elem, k))
                            for k in fields
                            if getattr(elem, k, None) not in (None, ())
                        }
                        if participants:
                            label = f"pattern:{pname}"
                            candidates.append(
                                (
                                    label,
                                    source,
                                    {"label": label},
                                    [
                                        {
                                            "kind": "pattern",
                                            "position": pos,
                                            "pattern": pname,
                                            "participants": participants,
                                        }
                                    ],
                                )
                            )

        if not candidates:
            return []
        verified = self._verify_board_items(game, candidates)
        targets = [{"label": label} for label, *_ in verified]
        if targets and not self._serve_optional(
            game,
            [
                ("b", src, address, item, target)
                for (_label, src, address, item), target in zip(verified, targets, strict=True)
            ],
        ):
            return []
        return targets

    def facts(self, game_id: str, position: dict, families: list[str] | None = None,
              view: str = "brief") -> dict:  # fmt: skip
        _check_brief_view(view)
        game = self.game(game_id)
        path = self.path(game, position)
        tree_view, nodes = self._node(game, path)
        tree_view, records = self._records(game, tree_view, nodes[-1], families or DEFAULT_FAMILIES)
        source = {"kind": "facts_tree", "rev": tree_view.rev}
        served = {name: {"ref": None, "record": record} for name, record in records.items()}
        self._serve(game, [("f", source, {"position": list(path), "family": name}, record,
                            served[name]) for name, record in records.items()])  # fmt: skip
        citable = self._serve_fact_items(game, tree_view, nodes[-1], path, records)
        if view == "brief":  # TO-D §2: the handles keep the full records
            shown = self._brief(game, tree_view, nodes[-1], path, records)
            for name, item in served.items():
                item["record"] = shown[name]
        out = {
            "position": self._position(game, tree_view, nodes[-1], path),
            "families": served,
            "budget_left": self._left(game),
        }
        if citable:
            out["citable"] = citable
        return out

    def _brief(self, game: Game, view, node, path, records: dict) -> dict:
        """TO-D §2.1: the brief views of `records` at `path`. `exchange` and `status` decide which
        pieces are kept; read here when the call did not ask for them (static, not served)."""

        if not {"pieces", "exchange", "status"} & set(records):
            return records
        # `exchange` and `status` decide the kept pieces: read only when `pieces` is asked for
        # (TO review F2: a `status` alone is brief too, and needs nothing else)
        needed = tuple(f for f in ("exchange", "status") if f not in records)
        extra = self._records(game, view, node, needed)[1] if needed and "pieces" in records else {}
        last_square = path[-1][2:4] if path else None
        return brief_families(records, records.get("exchange", extra.get("exchange")),
                              records.get("status", extra.get("status")), last_square)  # fmt: skip

    def squares(self, game_id: str, position: dict, squares: list[str]) -> dict:
        """LT-D §4: for each square, its piece and all its attackers and defenders by name (an
        empty square: the pieces attacking it, by reverse lookup of the full `pieces` records,
        re-review R2); pinned pieces included and marked, attackers with `can_move_there`; at a
        ply's position after its move, what the move changed. The `pieces` and `exchange` records
        are served under `f` handles, as `facts` serves them."""

        if (
            not isinstance(squares, list)
            or not 1 <= len(squares) <= SQUARES_MAX
            or not all(isinstance(q, str) and q in chess.SQUARE_NAMES for q in squares)
        ):
            raise AgentError(f"squares: 1 to {SQUARES_MAX} square names, not {squares!r}")
        game = self.game(game_id)
        path = self.path(game, position)
        tree_view, nodes = self._node(game, path)
        tree_view, records = self._records(game, tree_view, nodes[-1], ("pieces", "exchange"))
        source = {"kind": "facts_tree", "rev": tree_view.rev}
        refs: dict = {}
        self._serve(game, [("f", source, {"position": list(path), "family": name}, record,
                            refs.setdefault(name, {})) for name, record in records.items()])  # fmt: skip
        pieces = (records.get("pieces") or {}).get("pieces") or []
        entries = [square_entry(q, pieces, records.get("exchange")) for q in squares]
        ply_form = isinstance(position, dict) and "ply" in position
        after_move = ply_form and position.get("at", "after") == "after"
        if after_move and path:
            before = path[:-1]
            b_view, b_nodes = self._node(game, before)
            _, b_records = self._records(game, b_view, b_nodes[-1], ("pieces",))
            b_pieces = (b_records.get("pieces") or {}).get("pieces") or []
            for entry in entries:
                entry["changed_by_move"] = changed_by_move(entry["square"], b_pieces, pieces)
        self._serve_square_items(game, tree_view, nodes[-1], path, entries, pieces)
        return {
            "position": self._position(game, tree_view, nodes[-1], path),
            "squares": entries,
            "refs": {name: item.get("ref") for name, item in refs.items()},
            "note": SQUARES_NOTE,
            "budget_left": self._left(game),
        }

    # -- exploration (AG-D §3.4) ------------------------------------------------------------

    def explore(
        self, game_id: str, position: dict, moves: list[str] | None = None,
        search: bool | str = False,
        view: str = "brief", continue_with: str | None = None, length: int = CONTINUE_LENGTH,
    ) -> dict:  # fmt: skip
        """AG-D §3.4 with LT-D §2: the line's ledger; a line that ends the game answers its terminal
        value instead of a search (re-review R1). AF-D §2.3: at a game position whose analysis is
        stored, moves along an analysis line answer that line's `analysis_score` and
        `continue_with: "engine"` plays the rest of its PV, with no search; `search: "fresh"` also
        searches the line's end, beside it. Elsewhere, as LT: one search at the end of the moves,
        `continue_with` along its PV, each appended ply `source: "search"`."""

        _check_brief_view(view)
        if isinstance(search, str) and search.lower() in ("true", "false"):
            search = search.lower() == "true"  # the pilot: as v8's boolean parameter read them
        if search not in (False, True, "fresh"):
            raise AgentError(f'search is true, false or "fresh", not {search!r}')
        if continue_with not in (None, "engine"):
            raise AgentError(f'continue is "engine" or absent, not {continue_with!r}')
        if (
            isinstance(length, bool)
            or not isinstance(length, int)
            or not 1 <= length <= CONTINUE_MAX
        ):
            raise AgentError(f"length is an integer from 1 to {CONTINUE_MAX}, not {length!r}")
        game = self.game(game_id)
        base = self.path(game, position)
        board = self._board(game, base)
        ucis = []
        for ply, text in enumerate(moves or [], start=1):
            move = parse_move(board, str(text), ply)
            ucis.append(move.uci())
            board.push(move)
        terminal = terminal_score(board)
        wants = bool(search) or bool(continue_with)  # the pilot: an analysis line needs no search
        stored = self._analysis_at(game, base) if wants and terminal is None else None
        follow = _follow(stored, ucis) if stored else None
        if continue_with and not search and (follow is None or follow[2] != len(ucis)):
            raise AgentError(
                'continue: "engine" off the analysis lines plays a search line on: '
                "it needs search: true"
            )
        if follow is not None and follow[2] == len(ucis):
            return self._explore_analysis(game_id, game, position, moves or [], ucis, stored,
                                          follow, search, continue_with, length, view)  # fmt: skip
        answer = self._explore(game_id, position, moves, bool(search) and terminal is None, "agent")
        sources = ["agent"] * len(answer["plies"])
        searched_side = "white" if board.turn else "black"
        top = None
        if search and terminal is not None:
            answer["search"] = {"terminal": terminal_status(board)}
        elif search:
            top = ((answer.get("search") or {}).get("lines") or [None])[0]
        if continue_with and top:
            pv = [p["uci"] for p in top.get("pv") or []][:length]
            if pv:
                first_search = answer["search"]
                self._origin(answer, sources)  # its own `x`, before the continuation
                answer = self._explore(game_id, position, [*(moves or []), *pv], False, "agent")
                self.explored -= 1  # one call of the agent's
                answer["search"] = first_search
                sources += ["search"] * (len(answer["plies"]) - len(sources))
        answer["ledger"] = ledger(answer["plies"], answer["start"]["fen"], sources)
        self._origin(answer, sources)
        start_path = tuple(answer["start"]["from_root"])
        self._serve_material(
            game,
            answer["ref"],
            start_path,
            answer["end"]["from_root"][len(start_path) :],
            "agent",
            answer["ledger"],
            answer["ledger"],
        )
        if terminal is not None and search:
            answer["ledger"]["end_score"] = end_score(terminal, searched_side)
        elif top:
            answer["ledger"]["end_score"] = end_score(
                top.get("score"), searched_side, top.get("ref"), len(moves or [])
            ) | {"source": "search", "depth": top.get("depth")}
        if follow is not None:  # AF-D §2.3: where the moves left the analysis
            name, line, k = follow
            pv = line.get("pv") or []
            answer["departs_at"] = {
                "ply": k + 1, "line": name,
                "analysis_move": pv[k]["san"] if k < len(pv) else None,
                "analysis_score": self._analysis_score(stored, name, line, k),
            }  # fmt: skip
        return self._explore_end(game, answer, view)

    def _explore_end(self, game: Game, answer: dict, view: str) -> dict:
        end_board = self._board(game, tuple(answer["end"]["from_root"]))
        answer["ledger"]["end"]["status"] = terminal_status(end_board) or "normal"
        if view == "full":
            return answer
        end = tuple(answer["end"]["from_root"])
        tree_view, nodes = self._node(game, end)
        shown = self._brief(game, tree_view, nodes[-1], end, answer["end_facts"])
        return {**answer, "end_facts": shown}  # the handle keeps the full answer (TO-D §2.4)

    def _explore_analysis(self, game_id: str, game: Game, position: dict, moves: list, ucis: list,
                          stored: dict, follow: tuple, search, continue_with, length: int,
                          view: str) -> dict:  # fmt: skip
        """AF-D §2.3: the moves follow an analysis line (or there are none): its `analysis_score`,
        the rest of its PV for `continue_with`, and a session search only for `search: "fresh"`."""

        name, line, _ = follow
        pv = [p["uci"] for p in line.get("pv") or []]
        rest = pv[len(ucis) :][:length] if continue_with else []
        full = [*moves, *rest]
        end_board = self._board(game, self.path(game, position))
        for uci in [*ucis, *rest]:
            end_board.push_uci(uci)
        finished = terminal_score(end_board)  # review F4: a line that ends the game is not searched
        fresh = search == "fresh" and finished is None
        answer = self._explore(game_id, position, full, fresh, "agent")
        sources = ["agent"] * len(ucis) + ["analysis"] * (len(answer["plies"]) - len(ucis))
        answer["ledger"] = ledger(answer["plies"], answer["start"]["fen"], sources)
        self._origin(answer, sources)
        start_path = tuple(answer["start"]["from_root"])
        self._serve_material(
            game,
            answer["ref"],
            start_path,
            answer["end"]["from_root"][len(start_path) :],
            "agent",
            answer["ledger"],
            answer["ledger"],
        )
        scores = {}
        if ucis:
            scores[name] = self._analysis_score(stored, name, line, len(full))
        else:  # no moves: the root's value (the best line) and the move played there
            for role in ("best", "played"):
                found = (stored.get("roles") or {}).get(role)
                if found is not None:
                    scores[role] = self._analysis_score(stored, role, found, len(rest))
        answer["ledger"]["analysis_score"] = scores[name] if ucis else scores
        if continue_with and len(pv) - len(ucis) < length:
            answer["analysis_ends_at"] = len(full)
        if search == "fresh" and finished is not None:  # its terminal value, as LT-D §2 answers it
            answer["search"] = {"terminal": terminal_status(end_board)}
            side = "white" if end_board.turn else "black"
            answer["ledger"]["end_score"] = end_score(finished, side)
        if fresh:
            top = ((answer.get("search") or {}).get("lines") or [None])[0]
            if top is not None:
                end_board = self._board(game, tuple(answer["end"]["from_root"]))
                side = "white" if end_board.turn else "black"
                answer["ledger"]["end_score"] = end_score(
                    top.get("score"), side, top.get("ref"), len(full)
                ) | {"source": "search", "depth": top.get("depth")}
                compared = scores.get(name) if ucis else scores.get("best")
                self._disagreement(answer, compared, line, top,
                                   tuple(answer["end"]["from_root"]), end_board.fen())  # fmt: skip
        return self._explore_end(game, answer, view)

    def _origin(self, answer: dict, sources: list[str]) -> None:
        """AF-D §5.1: the `x` handle's plies' origins, on an `origin` line of the call."""

        if self.recorder is not None and answer.get("ref"):
            self.recorder.origin(answer["ref"], sources[: len(answer.get("plies") or [])])

    def _analysis_at(self, game: Game, base: tuple) -> dict | None:
        """AF-D §2.1: the analysis lines of the game position `base` — the stored record of the
        ply that starts there — or None: off the game's line, past its end, or not stored (no
        analysis is ever started here)."""

        ply = len(base) + 1
        if tuple(game.parsed.uci[: len(base)]) != tuple(base) or ply > len(game.parsed.sans):
            return None
        if not self._cached(game.parsed, ply):
            return None
        record, _, _ = self._analysed(game, game.parsed, ply)  # a cache hit: no engine, no charge
        return _stored(record, ply)

    def _analysis_score(self, stored: dict, name: str, line: dict, pv_followed: int) -> dict:
        record = stored["record"]
        first = (line.get("pv") or [{}])[0].get("san") or (line.get("move") or {}).get("san")
        profile = ((record.get("evaluation") or {}).get("search") or {}).get("profile")
        return analysis_score(
            line, root_ply=stored["ply"],
            evaluated_move=numbered(record["move_number"], record["side"], first or "?"),
            line_name=name, pv_followed=pv_followed, mover=stored["mover"], profile=profile,
        )  # fmt: skip

    def _disagreement(self, holder: dict, analysis: dict | None, line: dict, top: dict,
                      path: tuple, fen: str) -> None:  # fmt: skip
        """AF-D §2.6: an analysis score and a session search's, compared and recorded; nothing
        replaces the analysis."""

        if analysis is None:
            return
        entry = {
            "analysis": {k: analysis.get(k) for k in ("root_ply", "root", "evaluated_move", "line",
                                                        "pv_followed", "white_view", "depth",
                                                        "score_ref")},
            "search": {"path": list(path), "fen": fen, "white_view": score_text(top.get("score")),
                       "depth": top.get("depth"), "score_ref": top.get("ref")},
            "disagrees_with_analysis": disagrees(line.get("score"), top.get("score")),
        }  # fmt: skip
        holder["disagreement"] = entry
        if entry["disagrees_with_analysis"] and self.recorder is not None:
            self.recorder.disagreement(entry)

    def compare(self, game_id: str, position: dict, moves: list[str]) -> dict:
        """AG8-D §5: a line Calliope plays for the same reply, with one search at its end; its
        handle says `by: "calliope"` (neither the agent's line nor the engine's)."""

        return self._explore(game_id, position, moves, True, "calliope")

    def compare_lines(self, game_id: str, ply: int, length: int = COMPARE_LENGTH,
                      candidates: list[str] | None = None) -> dict:  # fmt: skip
        """TO-D §3: the played move's line, the best move's and the game's own continuation from
        the position before the ply, side by side: the material a ply (`x` handles) and each line's
        end search (`s` handle), one search a line; a line in the middle of an exchange is
        extended along that search's PV without searching again. LT-D §3: each line's ledger
        outcome; `candidates`, each played out with the engine's line; a `ranking` of every move
        for the side to move, each scored by one search after it (a move that ends the game from
        the board); the answer served under a `k` handle."""

        if (
            isinstance(length, bool)
            or not isinstance(length, int)
            or not 1 <= length <= COMPARE_MAX
        ):
            raise AgentError(f"length is an integer from 1 to {COMPARE_MAX}, not {length!r}")
        game = self.game(game_id)
        if (
            isinstance(ply, bool)
            or not isinstance(ply, int)
            or not 1 <= ply <= len(game.parsed.sans)
        ):
            raise AgentError(f"the game has plies 1 to {len(game.parsed.sans)}, not {ply!r}")
        if candidates is not None and (
            not isinstance(candidates, list)
            or not 1 <= len(candidates) <= COMPARE_CANDIDATES
            or not all(isinstance(c, str) for c in candidates)
        ):
            raise AgentError(f"candidates: 1 to {COMPARE_CANDIDATES} moves, not {candidates!r}")
        record, cached, _ = self._analysed(game, game.parsed, ply)  # as `ply` (review C2)
        subject = record["analysis"]["judgements"][0]
        played, best = subject.get("played"), subject.get("best")
        if best is not None and played is not None and best.get("rank") == played.get("rank"):
            best = None  # the played move is the best: its line is `played` (as the digest)
        base = tuple(game.parsed.uci[: ply - 1])
        cands = self._candidate_moves(game, base, ply, candidates)  # before any search (LT-D §3)
        sources = []
        if best is not None:
            sources.append(("best", "engine", [p["uci"] for p in best.get("pv") or []]))
        if played is not None:
            sources.append(("played", "engine", [p["uci"] for p in played.get("pv") or []]))
        sources.append(("game", "game", list(game.parsed.uci[ply - 1 :])))
        searches = {"run": 0, "stored": 0}
        lines = {}
        stored = _stored(record, ply)
        for name, kind, moves in sources:
            moves = moves[:length]
            if moves:
                lines[name] = self._compared_line(
                    game_id, game, base, moves, kind, length, searches
                )
                analysed = {"best": best, "played": played}.get(name) if kind == "engine" else None
                if analysed is not None:  # AF-D §2.4: the line's analysis score beside its search
                    line = lines[name]
                    line["analysis_score"] = self._analysis_score(stored, name, analysed,
                                                                  len(moves))  # fmt: skip
                    top = line.pop("_top", None)
                    if top is not None:
                        self._disagreement(line, line["analysis_score"], analysed, top,
                                           (*base, *moves), line.pop("_fen"))  # fmt: skip
            for line in lines.values():
                line.pop("_top", None)
                line.pop("_fen", None)
        if not lines:
            raise AgentError(f"ply {ply} has no line to compare")
        evaluation = record.get("evaluation") or {}
        root = {"at": "the position before the move"}
        for name, line in (("played", played), ("best", best or played)):
            root[name] = {"score": score_text(evaluation.get(name)),
                          "score_ref": (line or {}).get("ref")}  # fmt: skip
        answer = {
            "ply": ply,
            "move": numbered(record["move_number"], record["side"], record["san"]),
            "best_move": _numbered_best(record, (evaluation.get("best_move") or {}).get("san")),
            "from": {"ply": ply - 1, "fen": record["fen_before"]},
            "cached": cached,
            "root": root,
            "lines": lines,
        }
        if candidates is not None:
            self._rank(game_id, game, base, ply, length, cands, sources, answer, searches, stored)
        answer |= {"searches": searches,
                   "units": COMPARE_UNITS | (RANKING_UNITS if candidates is not None else {})}  # fmt: skip
        if candidates is not None:  # LT-D §3: the checker reads the ranking through `detail`
            digest = hashlib.sha256(canonical(answer)).hexdigest()
            source = {"kind": "comparison", "ply": ply, "answer": digest}
            address = {"ply": ply, "length": length, "candidates": list(candidates)}
            self._serve(game, [("k", source, address, answer, answer)])
        answer["budget_left"] = self._left(game)
        return answer

    def _candidate_moves(self, game: Game, base: tuple, ply: int, candidates) -> list[str]:
        """The candidates as UCI, each legal at the position before the ply (LT-D §3)."""

        if candidates is None:
            return []
        board = self._board(game, base)
        out = []
        for i, text in enumerate(candidates, start=1):
            try:
                out.append(parse_move(board, text, i).uci())
            except AgentError as error:
                raise AgentError(f"candidate {text!r} is not legal at ply {ply}'s position: "
                                 f"{error}") from error  # fmt: skip
        return out

    def _rank(self, game_id: str, game: Game, base: tuple, ply: int, length: int,
              candidates: list[str], sources: list, answer: dict, searches: dict,
              stored: dict) -> None:  # fmt: skip
        """LT-D §3 (review F4, re-review R1): the candidates' lines and the ranking. Every ranked
        move is scored the same way — one search at the position after it on the session's profile,
        in the mover's view — or, when the move ends the game, from the board; `root` is never
        ranked. A move whose search the budget refused is `unranked`."""

        board = self._board(game, base)
        mover = "white" if board.turn else "black"
        moves: list[tuple[str, str]] = [("played", game.parsed.uci[ply - 1])]
        best = next((ms[0] for name, _, ms in sources if name == "best" and ms), None)
        if best is not None:
            moves.append(("best", best))
        seen = {uci for _, uci in moves}
        cands = []
        for uci in candidates:  # UCI, checked by `_candidate_moves`
            if uci not in seen:
                seen.add(uci)
                moves.append(("candidate", uci))
                cands.append(uci)
        by_move = {}  # AF-D §2.4: each ranked move's analysis line, by its first move
        for name, line in stored["lines"]:
            pv = line.get("pv") or []
            if pv:
                by_move.setdefault(pv[0]["uci"], (name, line))
        from_analysis = all(uci in by_move for _, uci in moves)
        entries, searched = [], {}
        for role, uci in moves:
            if from_analysis:
                name, line = by_move[uci]
                entry = self._analysis_entry(game, base, uci, mover, stored, name, line)
                search = None
            else:
                entry, search = self._scored(game_id, game, base, uci, mover, searches)
                if uci in by_move:
                    name, line = by_move[uci]
                    entry["analysis_score"] = self._analysis_score(stored, name, line, 1)
                    top = ((search or {}).get("lines") or [None])[0]
                    if top is not None:
                        self._disagreement(entry, entry["analysis_score"], line, top,
                                           (*base, uci), entry["fen_after"])  # fmt: skip
            entries.append({"role": role, **entry})
            searched[uci] = search
        out_lines = []
        for uci in cands:
            if from_analysis:
                name, analysed = by_move[uci]
                pv = [p["uci"] for p in analysed.get("pv") or []][1:length]
                origin, top = "analysis", None
            else:
                top = ((searched.get(uci) or {}).get("lines") or [None])[0]
                pv = [p["uci"] for p in (top or {}).get("pv") or []][: length - 1]
                origin = "search"
            line = self._explore(game_id, {"from_root": list(base)}, [uci, *pv], False, "calliope")
            full = ledger(line["plies"], line["start"]["fen"], ["agent"] + [origin] * len(pv))
            self._origin(line, ["agent"] + [origin] * len(pv))
            out = {
                "move": full["plies"][0]["san"] if full["plies"] else uci,
                "moves": [p["move"]["san"] for p in line["plies"]],
                "material": [p["material_balance_white"] for p in line["plies"]],
                "ref": line["ref"], "ledger": outcome(full),
            }  # fmt: skip
            mat_target: dict = {}
            if self._serve_material(
                game, line["ref"], base, [uci, *pv], "calliope", full, mat_target
            ):
                out["material_ref"] = mat_target["ref"]
                if mat_target.get("side_refs"):
                    out["material_refs"] = mat_target["side_refs"]
            if from_analysis:
                out["analysis_score"] = self._analysis_score(stored, name, analysed, 1 + len(pv))
                out["end"] = {"ply": len(line["plies"])}
            else:
                out["end"] = {"ply": len(line["plies"]), "end_score_at": 1, "source": "search",
                              "score_ref": (top or {}).get("ref")}  # fmt: skip
            out_lines.append(out)
        if out_lines:
            answer["lines"]["candidates"] = out_lines
        ordered, unranked = ranking(entries, mover)
        answer["ranking"] = {"for": mover, "source": "analysis" if from_analysis else "search",
                             "profile": self.profile.name, "moves": ordered}  # fmt: skip
        if unranked:
            answer["ranking"]["unranked"] = unranked

    def _analysis_entry(self, game: Game, base: tuple, uci: str, mover: str, stored: dict,
                        name: str, line: dict) -> dict:  # fmt: skip
        """AF-D §2.4: a ranked move scored by its analysis line — the root's evaluation of it, read
        at the root; no search admitted."""

        before = self._board(game, base)
        after = self._board(game, (*base, uci))
        san = before.san(chess.Move.from_uci(uci))
        entry = {"move": numbered(before.fullmove_number, mover, san), "uci": uci,
                 "fen_after": after.fen()}  # fmt: skip
        terminal = terminal_score(after)
        if terminal is not None:
            return entry | {"for_mover": terminal, "terminal": terminal["terminal"],
                            "source": "board"}  # fmt: skip
        score = self._analysis_score(stored, name, line, 1)
        return entry | {
            "for_mover": for_side(line.get("score"), mover),
            "white_view": score["white_view"],
            "depth": line.get("depth"),
            "score_ref": line.get("ref"),
            "source": "analysis",
            "at": "the root, before the move",
            "analysis_score": score,
        }

    def _scored(self, game_id: str, game: Game, base: tuple, uci: str, mover: str,
                searches: dict) -> tuple[dict, dict | None]:  # fmt: skip
        """A ranked move's score (LT-D §3): from the board when the move ends the game (no search
        admitted or charged, re-review R1), else one search after it, in the mover's view."""

        path = (*base, uci)
        before = self._board(game, base)
        after = self._board(game, path)
        san = before.san(chess.Move.from_uci(uci))
        entry = {"move": numbered(before.fullmove_number, mover, san), "uci": uci,
                 "fen_after": after.fen()}  # fmt: skip
        terminal = terminal_score(after)
        if terminal is not None:
            return entry | {"for_mover": terminal, "terminal": terminal["terminal"],
                            "source": "board"}, None  # fmt: skip
        stored = self._engine().survey_stored(_search_root(game, path), self.profile)
        try:
            answer = self._explore(game_id, {"from_root": list(base)}, [uci], True, "calliope")
        except BudgetError:
            return entry | {"for_mover": None, "search": "budget"}, None
        searches["stored" if stored else "run"] += 1
        search = answer.get("search") or {}
        top = (search.get("lines") or [None])[0]
        if top is None:
            return entry | {"for_mover": None, "search": "none"}, search
        return entry | {
            "for_mover": for_side(top.get("score"), mover),
            "white_view": score_text(top.get("score")),
            "depth": top.get("depth"),
            "score_ref": top.get("ref"),
            "source": "search",
            "at": "after the move",
        }, search

    def _compared_line(self, game_id: str, game: Game, base: tuple, moves: list[str], kind: str,
                       length: int, searches: dict) -> dict:  # fmt: skip
        """One line of `compare_lines` (TO-D §3, review B2): its moves played by Calliope, one
        search at their end (refused by the budget or a game's end: none), the extension along
        that search's PV without another search, `end_score_at` naming the searched ply."""

        position = {"from_root": list(base)}
        end_path = (*base, *moves)
        out: dict = {"source": {kind: len(moves)}, "extended": 0}
        search = None
        ended = self._board(game, end_path).is_game_over(claim_draw=False)
        if not ended:
            stored = self._engine().survey_stored(_search_root(game, end_path), self.profile)
            try:
                answer = self._explore(game_id, position, moves, True, "calliope")
                search = answer.get("search")
                searches["stored" if stored else "run"] += 1
            except BudgetError:
                answer = self._explore(game_id, position, moves, False, "calliope")
                out["search"] = "budget"
        else:
            answer = self._explore(game_id, position, moves, False, "calliope")
        searched_ref = answer["ref"]
        given = {"engine": "analysis", "game": "game"}.get(kind, "agent")  # AF-D §5.1
        self._origin(answer, [given] * len(moves))  # review F2 of rev. 2: `searched.ref` too
        top = (search or {}).get("lines", [None])[0] if search else None
        pv = [m["uci"] for m in (top or {}).get("pv") or []]
        extension = _extension(self._board(game, end_path), moves, pv, length) if top else []
        if extension:
            answer = self._explore(game_id, position, [*moves, *extension], False, "calliope")
            out["extended"] = len(extension)
        all_moves = [*moves, *extension]
        out["moves"] = [p["move"]["san"] for p in answer["plies"]]
        out["material"] = [p["material_balance_white"] for p in answer["plies"]]
        plies_source = [given] * len(moves) + ["search"] * len(extension)
        full_ledger = ledger(answer["plies"], answer["start"]["fen"], plies_source)
        out["ledger"] = outcome(full_ledger)
        self._origin(answer, plies_source)
        out["ref"] = answer["ref"]
        mat_target: dict = {}
        if self._serve_material(
            game, answer["ref"], base, all_moves, "calliope", full_ledger, mat_target
        ):
            out["material_ref"] = mat_target["ref"]
            if mat_target.get("side_refs"):
                out["material_refs"] = mat_target["side_refs"]
        out["searched"] = {"ref": searched_ref, "plies": len(moves)}
        end = {"ply": len(all_moves), "material": out["material"][-1] if out["material"] else 0}
        if ended:
            status = (answer.get("end_facts") or {}).get("status") or {}
            end["status"] = {k: status.get(k) for k in ("checkmate", "stalemate", "side_to_move")}
        else:
            end["end_score"] = score_text((top or {}).get("score")) if top else None
            end["end_score_at"] = len(moves)
            end["score_ref"] = (top or {}).get("ref")
            if top:  # AF-D §2.4: one search, at the end of the given moves
                end["source"] = "search"
                end["depth"] = top.get("depth")
                out["_top"] = top
                out["_fen"] = self._board(game, end_path).fen()
            rest = (top or {}).get("pv") or []
            end["continuation"] = [p["san"] for p in rest[len(extension) : len(extension) + 5]]
        out["end"] = end
        return out

    def _explore(self, game_id: str, position: dict, moves, search: bool, by: str) -> dict:
        game = self.game(game_id)
        base = self.path(game, position)
        board = self._board(game, base)
        line = []
        for ply, text in enumerate(moves or [], start=1):
            move = parse_move(board, str(text), ply)
            line.append(move.uci())
            board.push(move)

        def hold():  # Calliope's comparison never waits for the engine (AG8-D §5)
            return self.engine_lock if by == "agent" else self.engine_lock.now()

        if search:  # admitted before any facts work, so a refusal leaves nothing half done
            with hold():  # the engine's result store is read (AG6-D §4.3)
                self._admit_search(game, (*base, *line))
        view, nodes = self._node(game, (*base, *line))
        start = len(base)
        steps = nodes[start:]
        plies = []
        if line:
            flow = material_flow(view, tuple(steps))
            for i, node in enumerate(steps[1:], start=1):
                frame = view.node(node)
                plies.append({
                    "ply": i,
                    "by": by,
                    "move": project(view.fact("move", node), frame),
                    "material_balance_white": flow.balance(FactColor.WHITE, i),
                })  # fmt: skip
        view, records = self._records(game, view, nodes[-1], EXPLORE_FAMILIES)
        source = {"kind": "facts_tree", "rev": view.rev}
        address = {"from": list(base), "moves": line}
        if by == "agent":
            self.explored += 1
        answer = {
            "start": self._position(game, view, nodes[start], base),
            "end": self._position(game, view, nodes[-1], (*base, *line)),
            "plies": plies,
            "end_facts": records,
            "units": {"material_balance_white": "points_v1"},
        }
        self._serve(game, [("x", source, address | {"by": by}, answer, answer)])
        if search:
            with hold():  # one search (AG6-D §4.3)
                answer["search"] = self._search(game, (*base, *line))
        answer["budget_left"] = self._left(game)
        return answer

    def _admit_search(self, game: Game, path) -> None:
        if self._board(game, path).is_game_over(claim_draw=False):
            raise AgentError("the game is over at that position: there is nothing to search")
        if not self._engine().survey_stored(_search_root(game, path), self.profile):
            self.budget.admit_search()  # a search the store holds is free

    def _reset_store(self) -> None:
        """Replace the search engine's result store with an empty one (AG4-D §3.3, review C6)."""

        self._search_engine = None

    def _engine(self) -> FactEngine:
        """The search engine of the current port: a restarted engine has a new, empty store
        (re-review N1)."""

        port = self.slot.port
        if self._search_engine is None or self._search_engine[0] is not port:
            self._search_engine = (port, FactEngine(engine=port))  # its store lives with it
        return self._search_engine[1]

    def _search(self, game: Game, path) -> dict:
        """One survey of the position in a one-node search tree (AG-D §3.4, C1)."""

        root = _search_root(game, path)
        request = OpenRequest(
            root=root,
            families=(),
            budget=SessionBudget(max_searches=1),
            engine=self.profile,
            root_expansion=ExpansionSpec(survey=True, comparison=False, attach_lines=False),
        )
        engine = self._engine()
        if (not engine.survey_stored(root, self.profile)
                and engine.stored_results >= self.limits.max_store_results):  # fmt: skip
            self._reset_store()  # only for a search admitted and about to run (review B4)
            engine = self._engine()
        try:
            tree = engine.open(request)  # a one-node tree, not kept (review B3)
        except SearchBudgetExhausted as error:
            raise BudgetError(f"{error}; left: {self.budget.left()}") from error
        except FactEngineError as error:
            raise AgentError(f"the search was refused: {error}") from error
        view = tree.view()
        bindings = view.searches(view.root)
        if not bindings:
            raise AgentError("the position has no search")
        search = view.search(bindings[0].search_id)
        frame = view.node(view.root)
        mover = frame.side_to_move
        lines = []
        for line in search.lines:
            board = chess.Board(frame.fen)
            sans = []
            for uci in line.pv:
                move = chess.Move.from_uci(uci)
                sans.append(board.san(move))
                board.push(move)
            score = project(line.score)
            record = {
                "rank": line.rank,
                "move": {"uci": line.move, "san": sans[0] if sans else None},
                "score": {"cp": score["value"]} if "value" in score else
                         {"mate": score["moves"] if score["winner"] == "white" else -score["moves"]},
                "wdl": None if isinstance(line.wdl, Unavailable) else project(line.wdl),
                "expected": None if isinstance(line.wdl, Unavailable) else expected(line.wdl, mover),
                "depth": line.depth,
                "pv": [{"uci": u, "san": s, "by": "engine"} for u, s in zip(line.pv, sans, strict=True)],
            }  # fmt: skip
            lines.append(record)
        # a regular search's id names its request, not its lines: the digest binds the handles
        # to this result, so another result after a store reset gets other handles (review B2)
        digest = hashlib.sha256(canonical(lines)).hexdigest()
        source = {"kind": "search", "position": list(path), "search": search.search_id,
                  "lines": digest}  # fmt: skip
        self._serve(game, [("s", source, {"rank": r["rank"], "fen": frame.fen, "path": list(path)},
                            r, r) for r in lines])  # fmt: skip
        return {
            "position": {"from_root": list(path), "fen": frame.fen},
            "profile": search.profile.name,
            "multipv": search.multipv,
            "lines": lines,
            "units": SCORE_UNITS | {"wdl": "permille_white"},
        }


def _stored(record: dict, ply: int) -> dict:
    """AF-D §2.1: a ply record's analysis lines — the subject's played, best and alternative
    lines, each once (by rank) for following and ranking — and `roles`, the played and the best
    line by role, both kept when the played move is the best (review F1 of rev. 2)."""

    subject = record["analysis"]["judgements"][0]
    roles = {r: subject[r] for r in ("best", "played") if subject.get(r) is not None}
    lines, ranks = [], set()
    for name, line in (("played", subject.get("played")), ("best", subject.get("best")),
                       *(("alternative", a) for a in subject.get("alternatives") or [])):  # fmt: skip
        if line is None or line.get("rank") in ranks:
            continue
        ranks.add(line.get("rank"))
        lines.append((name, line))
    return {"record": record, "ply": ply, "lines": lines, "roles": roles,
            "mover": record.get("side") or ("white" if ply % 2 else "black")}  # fmt: skip


def _follow(stored: dict, ucis: list[str]) -> tuple[str, dict, int] | None:
    """AF-D §2.3: the analysis line the moves follow longest — (its name, the line, how many of
    the moves lie on its PV), in the order played, best, alternatives; with no moves, the best
    line (the root's value) with 0. None when the position has no analysis lines."""

    lines = stored.get("lines") or []
    if not lines:
        return None
    if not ucis:  # the root's value: the best line, by role (review F1 of rev. 2)
        best = (stored.get("roles") or {}).get("best")
        return ("best", best, 0) if best is not None else (lines[0][0], lines[0][1], 0)
    best: tuple[str, dict, int] | None = None
    for name, line in lines:
        pv = [p["uci"] for p in line.get("pv") or []]
        k = 0
        while k < min(len(pv), len(ucis)) and pv[k] == ucis[k]:
            k += 1
        if best is None or k > best[2]:
            best = (name, line, k)
    if best is not None and best[2] == 0:  # no line shares the first move: compare with the best
        found = next(((n, ln) for n, ln in lines if n == "best"), lines[0])
        best = (found[0], found[1], 0)
    return best


def _search_root(game: Game, path) -> RootSpec:
    """The root of a search at `path`: the game's start and the moves to the position."""

    return RootSpec(fen=game.parsed.root.fen, moves=tuple(path))


def variation(parsed: ParsedGame, path) -> ParsedGame:
    """The game's start with `path` as its moves: the input of a judged move (AG-D §3.3)."""

    board = chess.Board(parsed.game.start_fen)
    moves, sans = [], []
    for uci in path:
        move = chess.Move.from_uci(uci)
        san = board.san(move)
        before = board.fen()
        board.push(move)
        moves.append(GameMove(san, uci, before, board.fen()))
        sans.append(san)
    game = GameInput(parsed.game.start_fen, tuple(moves), parsed.game.headers)
    return ParsedGame(game, tuple(sans), tuple(path), parsed.root, parsed.spec, ())


def _subject_judgement(record: dict, subject) -> bool:
    """A verified judgement proposition on the subject's own judgement (the first of its ply)."""

    found = record["judged"]  # the source of the proposition's own `judgement` field
    return (
        found["source"].get("kind") == "analysis"
        and found["source"]["path"] == list(subject)
        and found["address"].get("judgement") == 0
        and record["move"] == subject[-1]
    )


def _shown_text(game_id: str, document: dict, missing: list[int]) -> str:
    """`show_game`'s `content`: the game, the plies shown, those left out, and per ply its grade
    and whether a commentary is attached (AG3-D D10)."""

    grades = _glossary()["grades"]
    plies = document["plies"]
    shown = _ranges([p["ply"] for p in plies])
    lines = [f"게임 {game_id}: 분석된 수 {len(plies)}개를 판에 보여 줍니다 (수 {shown})."]
    if missing:
        lines.append(f"분석되지 않아 빠진 수: {_ranges(missing)} (ply로 분석하면 볼 수 있습니다).")
    for p in plies:
        dots = "." if p["side"] == "white" else "..."
        grade = grades.get(p["grade"], "판정 보류") if p["grade"] else "판정 보류"
        ai = " · AI 해설 있음" if "ai_commentary" in p else ""
        lines.append(f"{p['move_number']}{dots}{p['san']} (수 {p['ply']}): {grade}{ai}")
    return "\n".join(lines)


def _ranges(numbers: list[int]) -> str:
    out, start = [], None
    for k, n in enumerate(numbers):
        if start is None:
            start = n
        if k + 1 == len(numbers) or numbers[k + 1] != n + 1:
            out.append(str(start) if start == n else f"{start}–{n}")
            start = None
    return ", ".join(out)


@functools.cache
def _glossary() -> dict:
    return json.loads(prompt_text("glossary_ko_v1.json"))


def _check_view(view) -> None:
    if view not in VIEWS:
        raise AgentError(f"view is one of {', '.join(VIEWS)}, not {view!r}")


def _numbered_best(record: dict, san: str | None) -> str | None:
    """The best move at the ply's position, numbered as the ply's move is (`23.dxe5`)."""

    return None if san is None else numbered(record["move_number"], record["side"], san)


def _forcing(board: chess.Board, move: chess.Move) -> bool:
    return board.is_capture(move) or board.gives_check(move) or move.promotion is not None


def _extension(end: chess.Board, moves: list[str], pv: list[str], length: int) -> list[str]:
    """TO-D §3 step 3: moves of the end search's PV appended one at a time while a capture, a check
    or a promotion stands in the line's last two plies, up to `length` plies in all."""

    board = end.copy()  # `end` holds the whole path in its move stack (`Session._board`)
    last = board.move_stack[-min(2, len(moves)) :]
    probe = board.copy()
    for _ in last:
        probe.pop()
    flags: list[bool] = []
    for move in last:  # the forcing of the line's own last two plies
        flags.append(_forcing(probe, move))
        probe.push(move)
    out: list[str] = []
    for uci in pv:
        if len(moves) + len(out) >= length or not any(flags[-2:]):
            break
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            break
        flags.append(_forcing(board, move))
        board.push(move)
        out.append(uci)
    return out


def _check_brief_view(view) -> None:
    """TO-D §2: `explore` and `facts` answer `brief` (the default) or `full`."""

    if view not in BRIEF_VIEWS:
        raise AgentError(f"view is one of {', '.join(BRIEF_VIEWS)}, not {view!r}")


# `next` (AG6-D §7) on the one-ply path: advice in one Korean sentence; no call is refused for not
# following it.
NEXT_OPENED = (
    "대국 전체를 해설하려면 analyze_game으로 모든 수의 분석을 시작하세요. 한 수만 해설하려면 그 수를 "
    "ply로 읽으세요(요약판으로 답합니다; 항목 전체는 detail(ref))."  # TB-D B3
)
_NEXT_SUBMIT_ITEMS = (
    "읽은 장면들의 해설을 submit_commentary(items)로 4~5개씩 나눠 저장하세요. 핵심 장면은 5~9문장, 이유가 "
    "inaccuracy뿐인 장면은 3~5문장입니다(근거로 확인한 만큼). 저장해야 판에 나타납니다."
)
NEXT_REFUSED = (
    "분석된 수만 해설하세요: 나머지 수는 refused의 retry_after_seconds 뒤에 ply나 plies로 분석할 수 "
    "있고, 분석되지 않은 수는 기억으로 해설하지 않습니다."
)


def _next_digest(d: dict) -> str:
    text = (
        "이 수를 해설하려면 submit_commentary로 제출하세요: 문장의 cites에 핸들을 그대로 씁니다"
        f'(판정 "{d["judgement"]}", 클레임·라인·판의 변화의 ref). 클레임은 `as`의 역할로 저장됩니다. '
        "더 필요한 근거는 detail(ref)·judge_move·explore로 확인하세요."
    )
    if any(c["status"] == "inconclusive" for c in d["claims"]):
        text += " INCONCLUSIVE 클레임은 확인되지 않았다고만 씁니다."
    return text


CHECK = "commentary_check_v6"  # CV4-D; BL-D §6; ST-D §6: v5 without the notes


def _stated(ids: list, verified: dict, served: dict | None) -> tuple[list[int], set[str]]:
    """AG8-D §6.2: (the indexes of the board items `ids` give whole, their parts). A verified
    proposition belongs to an item when its canonical form is one of the item's; an item is given
    when all its propositions are. Read over a sentence's `states` for `states_items`, over its
    `cites` for the notes (CV4-D §2)."""

    states = [pid for pid in ids if pid in verified]
    forms = [canonical_record(verified[pid]) for pid in states]
    items, parts = [], set()
    for item in (served or {}).get("items", ()):
        if all(form in forms for form in item["canonical"]):
            items.append(item["index"])
            parts.add(item["part"])
    parts |= {proposition_part(verified[pid]) for pid in states}
    return items, parts


def _notes(sentences: list, cited: list[set[str]], served: dict | None) -> list[dict]:
    """AG8-D §6.4's notes (N-reason, N-reading; CV4-D §2) are off since `commentary_check_v6`
    (ST-D §6, owner O2): errors are met by what the agent is given, so none is given."""

    return []


def _next_submitted(outcomes: list[dict]) -> str:
    kinds = {o["outcome"] for o in outcomes}
    parts = []
    if "refused" in kinds:
        parts.append("거부된 항목은 violations를 고쳐 다시 제출하세요.")
    if "not_stored" in kinds:
        parts.append("저장되지 않은 항목은 같은 내용으로 다시 제출하세요(이미 저장된 것은 두 번 "
                     "저장되지 않습니다).")  # fmt: skip
    if kinds <= {"accepted", "duplicate"}:
        parts.append("저장된 해설은 show_game으로 판에 보여 주고, 채팅에는 짧은 요약만 쓰세요.")
    return " ".join(parts)


def _content_key(record: dict) -> bytes:
    """AG6-D F15: what makes two commentaries of a subject the same, free of what one process
    serves — handles and the facts tree's revision; the cited items' sources and addresses stay."""

    propositions = record.get("propositions") or []
    built = {
        p["id"]: f"built:{i}"
        for i, p in enumerate(propositions)
        if isinstance(p, dict) and "by_handle" in p
    }  # `<handle>:<part>`, by place (review B2)
    return canonical({
        "subject": record["subject"]["path"],
        "agent": record.get("agent"),
        "language": record.get("language"),
        "bundle": record.get("bundle"),
        "sentences": _stable(_renamed(record.get("sentences"), built)),
        "propositions": _stable(_renamed(propositions, built)),
    })  # fmt: skip


def _renamed(value, names: dict[str, str]):
    if isinstance(value, dict):
        return {k: _renamed(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_renamed(v, names) for v in value]
    return names.get(value, value) if isinstance(value, str) else value


def _stable(value):
    if isinstance(value, dict):
        if value.get("kind") == "facts_tree":
            value = {k: v for k, v in value.items() if k != "rev"}
        return {k: _stable(v) for k, v in value.items() if k != "ref" and not is_handle(v)}
    if isinstance(value, list):
        return [_stable(v) for v in value if not is_handle(v)]
    return value


def _summary(record: dict) -> dict:
    return {
        "grade": record["grade"],
        "label": record["label"],
        "text": record["text"],
    }


def _pv(fen: str, pv) -> list[dict]:
    board = chess.Board(fen)
    out = []
    for uci in pv:
        move = chess.Move.from_uci(uci)
        out.append({"uci": uci, "san": board.san(move), "by": "engine"})
        board.push(move)
    return out


# -- the game path's helpers (AG6-D §3.3, §3.6, §6, §7) -------------------------------------------


def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _check_game_path(count: int) -> None:
    if count > GAME_PATH_PLIES:
        raise AgentError(f"the game path takes games of at most {GAME_PATH_PLIES} plies, not "
                         f"{count}: read its plies with ply, judge_move, facts and explore")  # fmt: skip


def _capped_headers(headers) -> dict:
    """AG6-D §3.6: a header value of at most HEADER_CAP characters."""

    return {k: (v[: HEADER_CAP - 1] + "…" if isinstance(v, str) and len(v) > HEADER_CAP else v)
            for k, v in headers.items()}  # fmt: skip


def _numbered_move(parsed: ParsedGame, ply: int, san: str | None = None) -> str:
    """The ply's move, or `san` played at the ply's position, numbered."""

    board = chess.Board(parsed.game.moves[ply - 1].fen_before)
    side = "white" if board.turn == chess.WHITE else "black"
    return numbered(board.fullmove_number, side, parsed.sans[ply - 1] if san is None else san)


def _ply_summary(record: dict) -> dict:
    """What the overview and the moments read of a ply's record (AG6-D §3.3): its move, grade and
    label, the score after it, the best move, the loss and White's expected points."""

    evaluation = record.get("evaluation") or {}
    expected = (evaluation.get("expected") or {}).get("played")  # the mover's, in 1/2000
    white = None if expected is None else expected if record["side"] == "white" else 2000 - expected
    label = record.get("label")
    return {
        "ply": record["ply"],
        "san": record["san"],
        "move": numbered(record["move_number"], record["side"], record["san"]),
        "grade": record.get("grade"),
        "label": label.get("kind") if isinstance(label, dict) else label,
        "score": score_text(evaluation.get("played")),
        "best_move": (evaluation.get("best_move") or {}).get("san"),
        "loss": evaluation.get("loss"),
        "white_expected": white,
        "bundle": [record["bundle"]["tree"], record["bundle"]["graph"]],  # what it was made from
    }


MOMENT_REASONS = {
    "blunder": 1,
    "mistake": 2,
    "miss": 3,
    "brilliant": 4,
    "great": 5,
    "loss": 6,
    "turning_point": 7,
    "inaccuracy": 8,  # LM-D §2: ranked last, after the key moments
}  # fmt: skip (AG6-D §3.3's priorities)


def _moments(summaries: dict[int, dict]) -> list[dict]:
    """AG6-D §3.3: each analysed ply's reasons; one moment per ply; ranked by the best priority,
    then the larger loss, then the earlier ply; the first MOMENTS, in ply order."""

    ranked = _ranking(summaries)
    chosen = sorted(ranked[:MOMENTS], key=lambda m: m["ply"])
    return [{"ply": m["ply"], "move": m["move"], "reasons": m["reasons"]} for m in chosen]


def _ranking(summaries: dict[int, dict]) -> list[dict]:
    """Every analysed ply with a reason, in ranking order (RX1-D §3): `_moments` keeps the first
    MOMENTS of it, `rx_moments` reads all of it."""

    reasons: dict[int, list[str]] = {p: [] for p in summaries}
    for p, s in summaries.items():
        if s["grade"] in ("blunder", "mistake", "inaccuracy"):
            reasons[p].append(s["grade"])
        if s["label"] in ("miss", "brilliant", "great"):
            reasons[p].append(s["label"])
    losses = sorted((p for p, s in summaries.items() if (s["loss"] or 0) >= 150),
                    key=lambda p: (-summaries[p]["loss"], p))[:3]  # fmt: skip
    for p in losses:
        reasons[p].append("loss")
    for p, s in summaries.items():
        before = summaries.get(p - 1)
        if before is None or s["white_expected"] is None or before["white_expected"] is None:
            continue
        a, b = before["white_expected"], s["white_expected"]
        if (a < 1000 <= b or b < 1000 <= a) and abs(b - a) >= 300:
            reasons[p].append("turning_point")
    candidates = [p for p in reasons if reasons[p]]
    ranked = sorted(candidates, key=lambda p: (min(MOMENT_REASONS[r] for r in reasons[p]),
                                               -(summaries[p]["loss"] or 0), p))  # fmt: skip
    return [{"ply": p, "move": summaries[p]["move"],
             "reasons": sorted(reasons[p], key=MOMENT_REASONS.get)} for p in ranked]  # fmt: skip


RX_ERROR = ("blunder", "mistake")  # RX0-D §3.1: the two error moments
RX_SPECIAL = ("miss", "brilliant", "great")  # the special moment


def rx_moments(summaries: dict[int, dict]) -> dict:
    """RX0-D §3.1 over the whole ranking: two error moments, one special moment, a slot neither
    fills taken by the next ranked ply; fewer than three ranked plies is refused (`None`)."""

    ranked = _ranking(summaries)
    if len(ranked) < 3:
        return {"moments": None, "ranked": len(ranked)}
    slots: list[tuple[str, dict | None]] = []
    errors = [m for m in ranked if set(m["reasons"]) & set(RX_ERROR)][:2]
    slots += [("error", m) for m in errors] + [("error", None)] * (2 - len(errors))
    special = next((m for m in ranked if set(m["reasons"]) & set(RX_SPECIAL)
                    and m not in errors), None)  # fmt: skip
    slots.append(("special", special))
    taken = {m["ply"] for _, m in slots if m is not None}
    rest = iter(m for m in ranked if m["ply"] not in taken)
    chosen = []
    for slot, m in slots:
        filled = m is None
        if filled:
            m = next(rest)
        chosen.append({"ply": m["ply"], "move": m["move"], "reasons": m["reasons"], "slot": slot,
                       "filled": filled, "rank": ranked.index(m) + 1})  # fmt: skip
    return {"moments": chosen, "ranked": len(ranked)}


def _bounded_overview(answer: dict, moments: set[int]) -> dict:
    """AG6-D §3.6: under OVERVIEW_LIMIT by construction; should that change, the lines of plies
    that are not moments lose `best_move` and `loss`, then go (counted); still over: an error."""

    if len(_compact(answer)) <= OVERVIEW_LIMIT:
        return answer
    for line in answer["lines"]:
        if line["ply"] not in moments:
            line.pop("best_move", None)
            line.pop("loss", None)
    if len(_compact(answer)) > OVERVIEW_LIMIT:
        kept = [line for line in answer["lines"] if line["ply"] in moments]
        answer["not_shown"] = {"lines": len(answer["lines"]) - len(kept)}
        answer["lines"] = kept
    if len(_compact(answer)) > OVERVIEW_LIMIT:
        raise AgentError(f"the answer exceeds its size bound ({len(_compact(answer))} > "
                         f"{OVERVIEW_LIMIT})")  # fmt: skip
    return answer


def _view_text(game_id: str, view: dict, wanted: range, count: int) -> str:
    """`show_game`'s `content` (AG3-D D10, AG6-D §6.1): the analysed plies, the job's progress,
    the plies with commentary, what was left out and the other ranges."""

    grades = _glossary()["grades"]
    states = {e["ply"]: e for e in view["plies"]}
    analysed = sum(1 for e in view["plies"] if e["state"] == "analysed")
    lines = [f"게임 {game_id}: {count}수 가운데 {analysed}수가 분석되어 있습니다."]
    job = view["job"]
    if job is not None and job["state"] in ACTIVE:
        lines.append(f"분석 작업: {job['state']} {job['done']}/{job['total']}.")
    result = view["result"]
    if result is None:
        lines.append(f"수 {_ranges(list(wanted))}에는 아직 분석된 수가 없습니다: analyze_game으로 "
                     "분석을 시작하세요.")  # fmt: skip
        return "\n".join(lines)
    shown = [p["ply"] for p in result["plies"]]
    lines.append(f"판에 수 {_ranges(shown)}의 분석을 보여 줍니다.")
    missing = [p for p in wanted if states[p]["state"] != "analysed"]
    if missing:
        lines.append(f"분석되지 않은 수: {_ranges(missing)}.")
    omitted = view["omitted"]
    for kind, word in (("records", "분석"), ("commentary", "해설")):
        if omitted[kind]:
            lines.append(f"크기 때문에 판에 담지 못한 {word}: 수 {_ranges(omitted[kind])} — "
                         "show_game(plies=…)로 더 좁은 범위를 여세요.")  # fmt: skip
    if count > len(wanted):
        lines.append(f"이 판은 수 {_ranges(list(wanted))}입니다. 다른 범위는 show_game(plies=…)로 "
                     "엽니다.")  # fmt: skip
    for p in result["plies"]:
        dots = "." if p["side"] == "white" else "..."
        grade = grades.get(p["grade"], "판정 보류") if p["grade"] else "판정 보류"
        ai = " · AI 해설 있음" if "ai_commentary" in p else ""
        lines.append(f"{p['move_number']}{dots}{p['san']} (수 {p['ply']}): {grade}{ai}")
    return "\n".join(lines)


def _next_job(job: dict | None) -> str:
    """`next` after `analyze_game` (AG6-D §7, re-review B8)."""

    if job is None:
        return "analyze_game으로 분석을 시작하세요."
    state = job["state"]
    if state in ("queued", "running") or (
        state == "waiting" and job.get("resume_after_seconds", 0) <= WAIT_LIMIT
    ):
        return f"analyze_game(wait_seconds={WAIT_LIMIT})으로 끝날 때까지 기다리세요."
    if state == "waiting":
        return ("분석이 시간당 예산을 다 써 resume_after_seconds 뒤에 이어집니다. 지금까지 분석된 "
                "수로 game_overview를 보고, 나머지가 언제 이어지는지 사용자에게 알리세요. 그 "
                "전에는 analyze_game을 다시 부르지 마세요.")  # fmt: skip
    if state == "done":
        return "game_overview로 대국의 흐름과 중요한 장면을 보세요."
    return "analyze_game을 다시 부르면 이어서 분석합니다(이미 분석된 수는 그대로 씁니다)."


def _annotate(digest: dict, relations: dict, answer: dict) -> None:
    """MS-D §5: each listed relation claim with its relation (kind, place, time, pieces) and its
    link to its consequence (by handle); a claim §6 settles under a board item leaves `claims`
    there."""

    refs = {c["id"]: c.get("ref") for c in answer["analysis"]["claims"]}
    by_ref = {refs[cid]: read for cid, read in relations.items() if refs.get(cid)}
    for entry in digest.get("claims", ()):
        read = by_ref.get(entry.get("ref"))
        if read is None:
            continue
        r = read.relation
        place = {"at": r.place.at}
        if r.place.at == "line":  # the engine line: its search and rank (review N1)
            place |= {"ply": r.place.ply, "search": r.place.search, "rank": r.place.rank}
        entry["relation"] = {"kind": r.kind, "place": place, "time": r.time,
                             "pieces": [[name, p.square] for name, p in r.roles]}  # fmt: skip
        if read.link is not None:
            link = {"kind": read.link.kind, "to": refs.get(read.link.to)}
            if read.link.did is not None:
                link["did"] = read.link.did
            entry["link"] = link
