"""RG-1: score blind ratings of the packet against its key.

    python -m tools.refgames.score_blind KEY.json RATINGS.json [RATINGS.json ...]

Per rater, and per query set (`own...` the owner's game, `club...` the club games): the share of
yes / weak / no among the references that stood (chosen as similar and passed the engine's check)
and among the random ones, and how many positions had at least one standing reference rated yes.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def score(key: dict, ratings: dict) -> dict:
    out = {}
    for qid, labels in key.items():
        group = "owner" if qid.startswith("own") else "club"
        row = out.setdefault(group, {"near": Counter(), "random": Counter(), "positions": 0, "positions_yes": 0})
        row["positions"] += 1
        hit = False
        for label, kind in labels.items():
            rating = str((ratings.get(label) or {}).get("rating", "missing")).lower()
            row[kind][rating] += 1
            hit |= kind == "near" and rating == "yes"
        row["positions_yes"] += hit
    return {g: {"near": dict(r["near"]), "random": dict(r["random"]), "positions": r["positions"],
                "positions_with_a_yes": r["positions_yes"]} for g, r in out.items()}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    args = argv or sys.argv[1:]
    key = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    for path in args[1:]:
        ratings = json.loads(Path(path).read_text(encoding="utf-8"))
        print(Path(path).name, json.dumps(score(key, ratings), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
