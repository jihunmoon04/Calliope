"""The ply cache (AS-D §4): one bundle pair per normalized ply request, reused by replay.

A just-analysed ply is written, its files read back and compared byte for byte with what was
saved, and the analysis the pipeline made is used (`checked: "written"`, CC-D C1): that loading
those bytes gives the same analysis is the storage code's property, proved by the tests; with
`verify_writes` the pair is loaded back and saved again, as before CC-D (`checked: "replayed"`).
A found ply is loaded from its files (`checked: "replayed"`). Pairs written or loaded are kept in a
bounded in-process LRU, keyed by the key and the digests of the bytes read, so the same bytes are
not replayed twice (CC-D C2).

Two processes may share the cache (AG-D §9): a reader holds the key's shared lock while it reads
the pair, a writer the exclusive lock while it checks again and writes it (`fcntl.flock` on
`<key>.lock`, one file per key, never removed).
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

if sys.platform == "win32":
    import ctypes
    import ctypes.wintypes
    import msvcrt

    _LOCKFILE_EXCLUSIVE_LOCK = 0x00000002

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", ctypes.wintypes.DWORD),
            ("OffsetHigh", ctypes.wintypes.DWORD),
            ("hEvent", ctypes.wintypes.HANDLE),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LockFileEx.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _kernel32.LockFileEx.restype = ctypes.wintypes.BOOL
    _kernel32.UnlockFileEx.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _kernel32.UnlockFileEx.restype = ctypes.wintypes.BOOL

    def _lock_file(handle, exclusive: bool) -> None:
        overlapped = _Overlapped()
        flags = _LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0
        os_handle = msvcrt.get_osfhandle(handle.fileno())
        if not _kernel32.LockFileEx(os_handle, flags, 0, 1, 0, ctypes.byref(overlapped)):
            raise ctypes.WinError(ctypes.get_last_error())

    def _unlock_file(handle) -> None:
        overlapped = _Overlapped()
        os_handle = msvcrt.get_osfhandle(handle.fileno())
        if not _kernel32.UnlockFileEx(os_handle, 0, 1, 0, ctypes.byref(overlapped)):
            raise ctypes.WinError(ctypes.get_last_error())
else:
    import fcntl

    def _lock_file(handle, exclusive: bool) -> None:
        fcntl.flock(handle, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)

    def _unlock_file(handle) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)

from calliope.facts import FactEngine, StoredTreeError
from calliope.reasoning import StoredGraphError
from calliope.reasoning.storage import load, save
from calliope.results import Bundle
from calliope.server.files import atomic_write, long_path, read_or_none

KEY_VERSION = "ply_key_v1"
CHECKED = ("written", "replayed")  # how a pair was checked (CC-D C5)
MAX_LOADED = 64  # kept pairs (CC-D §3.2, owner Q2)
MAX_LOADED_MB = 256  # estimated memory of the kept pairs
# the estimate: about the mean ratio measured (CC-D §0.3: 0.055 MB per KB of files; the largest,
# 0.118, kept a 33-ply game from fitting; owner, 2026-10-17, CC-D §11)
BYTES_PER_FILE_BYTE = 60


class StoreFailed(Exception):
    """A just-stored bundle failed its check (AS-D §3, CC-D §2.1): a defect."""


@dataclass(frozen=True, slots=True)
class Loaded:
    """A ply's analysis and rendered text with the bundle of their files. Shared, never copied:
    stored analyses are read-only (AG-D A6, CC-D §3.3)."""

    analysis: object  # Analysis: the pipeline's ("written") or replayed from the files
    rendered: object  # RenderedExplanation
    bundle: Bundle
    checked: str = "replayed"  # CHECKED (CC-D C5)


def canonical(value) -> bytes:
    """Compact UTF-8 JSON with sorted keys: the preimage of the cache key and the job id."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class PlyCache:
    def __init__(
        self,
        root: Path,
        *,
        verify_writes: bool = False,
        max_loaded: int = MAX_LOADED,
        max_loaded_mb: int = MAX_LOADED_MB,
    ) -> None:
        if max_loaded < 0 or max_loaded_mb < 0:
            raise ValueError("max_loaded and max_loaded_mb are at least 0 (0: nothing is kept)")
        self.root = root
        self.verify_writes = verify_writes
        self.max_loaded = max_loaded
        self.max_loaded_bytes = max_loaded_mb * 1024 * 1024
        self._kept: OrderedDict[tuple[str, str, str], tuple[Loaded, int]] = OrderedDict()
        self._kept_bytes = 0  # their estimated memory
        self._guard = threading.Lock()  # the LRU and the counts (CC-D §3.4)
        self.counts = {"written": 0, "replayed": 0, "reused": 0}

    @staticmethod
    def key(request, build_digest: str, identity, profile) -> str:
        """The sha256 of AS-D §4's preimage; `request` is `normalized_ply(...)`."""

        preimage = {
            "v": KEY_VERSION,
            "build": build_digest,
            "engine": list(identity.fingerprint()),
            "profile": list(profile.fingerprint()),
            "root": {"fen": request.root.fen, "moves": list(request.root.moves)},
            "moves": list(request.moves),
            "target": request.target,
            "budget": asdict(request.budget),
            "language": request.language,
            "grading": asdict(request.grading),
        }
        return hashlib.sha256(canonical(preimage)).hexdigest()

    def paths(self, key: str) -> tuple[Path, Path]:
        folder = long_path(self.root / key[:2])
        return folder / f"{key}.tree", folder / f"{key}.graph"

    @contextmanager
    def lock(self, key: str, *, exclusive: bool) -> Iterator[None]:
        """The key's inter-process lock (AG-D §9); a shared one is not taken on a key whose folder
        does not exist yet (nothing to read)."""

        tree_path, _ = self.paths(key)
        parent = long_path(tree_path.parent)
        if exclusive:
            parent.mkdir(parents=True, exist_ok=True)
        elif not parent.is_dir():
            yield
            return
        with open(parent / f"{key}.lock", "a+b") as handle:
            _lock_file(handle, exclusive)
            try:
                yield
            finally:
                _unlock_file(handle)

    def holds(self, key: str) -> bool:
        """Are the key's files there? The graph file, written last, exists (CC-D §3.1); nothing
        is read or checked — a guess for the prefetch (PF-D §4.2), never a hit."""

        return long_path(self.paths(key)[1]).exists()

    def get(self, key: str, expected, build) -> Loaded | None:
        """The stored ply, or None on a miss (AS-D §4, review B2): a missing or unreadable file,
        a tree or graph that fails to load, or another request or build."""

        with self.lock(key, exclusive=False):
            return self._get(key, expected, build)

    def _get(self, key: str, expected, build) -> Loaded | None:
        """Under the key's lock: the bytes read are one generation of the pair (CC-D §3.1)."""

        tree_path, graph_path = self.paths(key)
        graph = read_or_none(graph_path)  # written last: present means the pair was complete
        tree = read_or_none(tree_path) if graph is not None else None
        if tree is None or graph is None:
            return None
        bundle = _bundle(tree, graph)
        kept = self._kept_pair(key, bundle)
        if kept is not None and _matches(kept.analysis, expected, build):
            with self._guard:
                self.counts["reused"] += 1
            return kept
        try:
            analysis, rendered = load(FactEngine(), tree, graph)
        except (StoredTreeError, StoredGraphError):
            return None
        if not _matches(analysis, expected, build):
            return None
        loaded = Loaded(analysis, rendered, bundle, "replayed")
        self._keep(key, loaded, len(tree) + len(graph), "replayed")
        return loaded

    def put(self, key: str, analysis, rendered, expected, build) -> Loaded:
        """Store a just-analysed ply (`_put`, CC-D §2.1). Under the key's exclusive lock; a sound
        pair another process wrote meanwhile is used as it is (AG-D §9)."""

        with self.lock(key, exclusive=True):
            found = self._get(key, expected, build)
            if found is not None:
                return found
            return self._put(key, analysis, rendered, expected, build)

    def _put(self, key: str, analysis, rendered, expected, build) -> Loaded:
        """CC-D §2.1: save, write (tree first, graph last), read both back and compare the bytes,
        check the request and build; with `verify_writes`, also load the bytes back and save them
        again (AS-D §3 as before). Any failure removes both files."""

        tree, graph = save(analysis, rendered)
        raw_tree, raw_graph = self.paths(key)
        tree_path, graph_path = long_path(raw_tree), long_path(raw_graph)
        checked = "replayed" if self.verify_writes else "written"
        try:
            # inside the check: a write that fails part-way leaves no pair of two generations
            # (review F1)
            atomic_write(raw_tree, tree)
            atomic_write(raw_graph, graph)
            back_tree, back_graph = tree_path.read_bytes(), graph_path.read_bytes()
            if (back_tree, back_graph) != (tree, graph):
                raise StoreFailed("the files read back are not the bytes written")
            if self.verify_writes:
                analysis, rendered = load(FactEngine(), back_tree, back_graph)
                if save(analysis, rendered) != (tree, graph):
                    raise StoreFailed("the re-loaded analysis saves to other bytes")
            if not _matches(analysis, expected, build):
                raise StoreFailed("the stored request or build is not the expected one")
        except (OSError, StoredTreeError, StoredGraphError, StoreFailed) as error:
            graph_path.unlink(missing_ok=True)
            tree_path.unlink(missing_ok=True)
            raise StoreFailed(f"{type(error).__name__}: {error}") from error
        loaded = Loaded(analysis, rendered, _bundle(tree, graph), checked)
        self._keep(key, loaded, len(tree) + len(graph), checked)
        return loaded

    # -- the kept pairs (CC-D C2) ----------------------------------------------------------------

    def _kept_pair(self, key: str, bundle: Bundle) -> Loaded | None:
        with self._guard:
            entry = self._kept.get((key, bundle.tree, bundle.graph))
            if entry is None:
                return None
            self._kept.move_to_end((key, bundle.tree, bundle.graph))
            return entry[0]

    def _keep(self, key: str, loaded: Loaded, file_bytes: int, checked: str) -> None:
        """Count the pair and keep it, least recently used evicted until both bounds hold; a pair
        whose estimate alone passes the memory bound is not kept."""

        estimate = file_bytes * BYTES_PER_FILE_BYTE
        with self._guard:
            self.counts[checked] += 1
            if self.max_loaded == 0 or estimate > self.max_loaded_bytes:
                return
            name = (key, loaded.bundle.tree, loaded.bundle.graph)
            old = self._kept.pop(name, None)
            if old is not None:
                self._kept_bytes -= old[1]
            self._kept[name] = (loaded, estimate)
            self._kept_bytes += estimate
            while len(self._kept) > self.max_loaded or self._kept_bytes > self.max_loaded_bytes:
                _, (_, dropped) = self._kept.popitem(last=False)
                self._kept_bytes -= dropped

    def file_digests(self, key: str) -> tuple[str, str] | None:
        """The sha256 of the key's tree and graph as they are now, read under the key's shared lock,
        or None when the pair is not whole (AG6b: what a kept summary was made from)."""

        tree_path, graph_path = self.paths(key)
        with self.lock(key, exclusive=False):
            graph = read_or_none(graph_path)
            tree = read_or_none(tree_path) if graph is not None else None
        if tree is None or graph is None:
            return None
        # the bytes, every time: a file's inode, size and mtime do not prove its content (review
        # B9); a pair is about 70 KB, a 600-ply game's about 43 MB, hashed in about 0.03 s
        return hashlib.sha256(tree).hexdigest(), hashlib.sha256(graph).hexdigest()

    # -- the persisted summaries (A1) -------------------------------------------------------------

    def summary_path(self, key: str) -> Path:
        """`<key>.summary` beside the pair: what a reader of the pair made of it, as JSON."""

        return long_path(self.root / key[:2]) / f"{key}.summary"

    def stored_summary(self, key: str, stamp: str, digests: tuple[str, str]) -> dict | None:
        """The summary kept beside the key's pair, or None: a missing, unreadable or damaged file,
        or one written with another `stamp` (the format and code it was made by) or of files whose
        digests are not `digests` (the pair as it is now, `file_digests`). Never a guess: the
        caller checks `digests` against the files it reads, and a None is rebuilt by replay."""

        data = read_or_none(self.summary_path(key))
        if data is None:
            return None
        try:
            doc = json.loads(data)
        except ValueError:
            return None
        if (
            not isinstance(doc, dict)
            or doc.get("stamp") != stamp
            or doc.get("key") != key
            or doc.get("files") != list(digests)
            or not isinstance(doc.get("summary"), dict)
        ):
            return None
        return doc["summary"]

    def store_summary(self, key: str, stamp: str, digests: tuple[str, str], summary: dict) -> None:
        """Keep `summary` of the pair whose file digests are `digests`, written atomically (a reader
        sees the old file or the new one, never part of one); `OSError` when it cannot be written.
        No key lock: the digests in the file say which generation of the pair it is of."""

        doc = {"stamp": stamp, "key": key, "files": list(digests), "summary": summary}
        data = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
        atomic_write(self.summary_path(key), data)

    def kept_keys(self) -> set[str]:
        """The keys a kept pair is held for: a reader of many plies reads these first, so a read
        in order does not evict what it is about to ask for (AG6b)."""

        with self._guard:
            return {name[0] for name in self._kept}

    def kept(self) -> dict:
        """How many pairs are kept and their estimated memory (CC-D §3.2)."""

        with self._guard:
            return {"pairs": len(self._kept), "estimated_bytes": self._kept_bytes}


def _matches(analysis, expected, build) -> bool:
    return analysis.round_zero.request == expected and analysis.build == build


def _bundle(tree: bytes, graph: bytes) -> Bundle:
    return Bundle(hashlib.sha256(tree).hexdigest(), hashlib.sha256(graph).hexdigest(), stored=True)
