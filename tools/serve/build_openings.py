"""Build `src/calliope/server/data/openings.tsv` from lichess-org/chess-openings (CC0 1.0).

    python -m tools.serve.build_openings DIR COMMIT

DIR holds the five source files `a.tsv` … `e.tsv` (columns eco, name, pgn) of the repository at
COMMIT. Each line is replayed with python-chess and written as `eco`, `name`, `epd` (the position
after the line: board, side to move, castling, a legal en passant square), so the server reads the
table without parsing any PGN. Several names can reach one position (a transposition): the most
specific one, the longest name, is kept. The file starts with a comment naming the source and its
commit.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import chess

OUT = Path(__file__).resolve().parents[2] / "src/calliope/server/data/openings.tsv"
SOURCE = "https://github.com/lichess-org/chess-openings"


def build(source: Path, commit: str) -> list[tuple[str, str, str]]:
    by_epd: dict[str, tuple[str, str]] = {}
    for letter in "abcde":
        lines = (source / f"{letter}.tsv").read_text(encoding="utf-8").splitlines()
        for line in lines[1:]:
            eco, name, pgn = line.split("\t")
            board = chess.Board()
            for token in pgn.split():
                if token.endswith("."):
                    continue
                board.push_san(token)
            epd = board.epd()
            kept = by_epd.get(epd)
            if kept is None or len(name) > len(kept[1]):
                by_epd[epd] = (eco, name)
    return sorted((eco, name, epd) for epd, (eco, name) in by_epd.items())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("commit")
    args = parser.parse_args(argv)
    rows = build(args.source, args.commit)
    header = f"# {SOURCE} @ {args.commit} (CC0 1.0): eco, name, epd\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(header + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    print(f"{len(rows)} positions -> {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
