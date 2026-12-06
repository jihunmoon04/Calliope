"""RG-0: amateur games from the head of a Lichess monthly dump (CC0), for the experiment.

    python3.14 -m tools.refgames.amateur DUMP.pgn.zst OUT.pgn --low 600 --high 1200 --parts 3

Reads a zstd-compressed PGN (a truncated download is fine: the last, cut game is dropped), keeps
the standard games whose both ratings lie in [low, high], played at rapid or blitz with a result,
and writes them in `parts` files `OUT-1.pgn` ... for the experiment's parallel scan. Needs Python
3.14's `compression.zstd`.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ELO = re.compile(r'^\[(White|Black)Elo "(\d+)"\]$', re.M)
EVENT = re.compile(r'^\[Event "([^"]*)"\]$', re.M)
RESULT = re.compile(r'^\[Result "(1-0|0-1|1/2-1/2)"\]$', re.M)


def games(path: Path):
    import compression.zstd as zstd

    buffer = ""
    with zstd.open(path, "rb") as raw:
        try:
            while chunk := raw.read(1 << 20):
                buffer += chunk.decode("utf-8", errors="replace")
                parts = buffer.split("\n\n[Event ")
                for part in parts[:-1]:
                    yield part if part.startswith("[Event ") else "[Event " + part
                buffer = parts[-1]
        except Exception:  # noqa: BLE001 - a truncated download ends the stream
            return


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dump", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--low", type=int, default=600)
    parser.add_argument("--high", type=int, default=1200)
    parser.add_argument("--parts", type=int, default=3)
    args = parser.parse_args(argv)
    outs = [open(args.out.with_name(f"{args.out.stem}-{i + 1}.pgn"), "w", encoding="utf-8") for i in range(args.parts)]
    seen = kept = 0
    for text in games(args.dump):
        seen += 1
        event = EVENT.search(text)
        if not event or not ("Rapid" in event[1] or "Blitz" in event[1]) or "Rated" not in event[1]:
            continue
        elos = dict((m[0], int(m[1])) for m in ELO.findall(text))
        if len(elos) < 2 or not all(args.low <= e <= args.high for e in elos.values()) or not RESULT.search(text):
            continue
        outs[kept % args.parts].write(text.strip() + "\n\n")
        kept += 1
    for f in outs:
        f.close()
    print(f"{seen} games read, {kept} kept")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
