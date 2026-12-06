"""RG-1: the whole Lichess broadcast archive (CC BY-SA 4.0), comments stripped, one PGN a month.

    python3.14 -m tools.refgames.fetch DIR

Downloads each month of https://database.lichess.org/broadcast/list.txt not yet in DIR, streams
it through Python 3.14's `compression.zstd`, drops the `{...}` comments (engine evaluations,
clocks), and writes `broadcast-YYYY-MM.pgn`. The compressed file is not kept.
"""

from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

LIST = "https://database.lichess.org/broadcast/list.txt"
COMMENT = re.compile(r"\s*\{[^}]*\}")
AGENT = {"User-Agent": "Calliope (local chess commentary app)"}


def fetch(url: str, out: Path) -> int:
    import compression.zstd as zstd

    tmp = out.with_suffix(".part")
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=120) as response, zstd.open(response, "rb") as raw, \
            open(tmp, "w", encoding="utf-8") as dst:  # fmt: skip
        rest = ""
        while chunk := raw.read(1 << 22):
            text = rest + chunk.decode("utf-8", errors="replace")
            cut = text.rfind("\n")
            body, rest = text[: cut + 1], text[cut + 1 :]
            dst.write(COMMENT.sub("", body))
        dst.write(COMMENT.sub("", rest))
    tmp.replace(out)
    return out.stat().st_size


def main(argv: list[str] | None = None) -> int:
    directory = Path((argv or sys.argv[1:])[0])
    directory.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(LIST, headers=AGENT), timeout=60) as response:
        urls = response.read().decode().split()
    for url in urls:
        month = re.search(r"(\d{4}-\d{2})", url)[1]
        out = directory / f"broadcast-{month}.pgn"
        if out.exists():
            continue
        size = fetch(url, out)
        print(f"{month} {size // 1_000_000} MB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
