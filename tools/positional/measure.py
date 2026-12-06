"""PX-D P0: the index measured on RG-1's 41 queries (§9, step 1). Not product code.

    python -m tools.positional.measure INDEX.sqlite QUERIES.json [--found FOUND.json] [--engine PATH] --out OUT.json

For each query: games found at the floors 1800, 2000 and 2200 with lenient material, and at 2000
without it; the nearest distance; the games within `CLOSE`; the query's time. With `--engine`, the
references at 2000 also pass §3.3's filter 1, and the five kept are recorded.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import chess
import chess.engine

from tools.positional.filters import blunder
from tools.positional.index import FLOOR, Index

FLOORS = (1800, 2000, 2200)
CLOSE = 20.0  # RG-0's addendum: references at 17 or less were close
WRITER = 5  # §3.3, filter 3


def _summary(found: dict) -> dict:
    refs = found["references"]
    return {"exact_games": found["exact_games"], "games": found["games"],
            "nearest": refs[0]["distance"] if refs else None,
            "close": sum(r["distance"] <= CLOSE for r in refs),
            "lenient_refs": sum(r["stage"] == "lenient" for r in refs), "seconds": found["seconds"]}  # fmt: skip


def measure(ix: Index, queries: list[dict], engine_path: str | None) -> dict:
    rows = []
    engine = None
    if engine_path:
        engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    try:
        for q in queries:
            exclude = {tuple(x) for x in q.get("exclude", [])}
            row = {"id": q["id"], "set": q.get("set"), "open": q.get("open"),
                   "pieces": chess.popcount(chess.Board(q["fen"]).occupied)}  # fmt: skip
            for floor in FLOORS:
                row[f"floor{floor}"] = _summary(ix.query(q["fen"], floor=floor, exclude=exclude))
            row["floor2000_strict"] = _summary(
                ix.query(q["fen"], floor=FLOOR, exclude=exclude, lenient=False)
            )
            if engine:
                kept, dropped = [], []
                for ref in ix.query(q["fen"], floor=FLOOR, exclude=exclude)["references"]:
                    if len(kept) >= WRITER:
                        break
                    b = blunder(engine, ref)
                    h = ref["headers"]
                    item = {"game": f"{h.get('White')} – {h.get('Black')} {h.get('Date', '')[:4]}", "ply": ref["ply"],
                            "distance": ref["distance"], "stage": ref["stage"]}  # fmt: skip
                    (dropped if b else kept).append({**item, **({"blunder": b} if b else {})})
                row["writer"] = {"kept": kept, "dropped": dropped}
            rows.append(row)
            print(q["id"], json.dumps(row["floor2000"]), file=sys.stderr)
    finally:
        if engine:
            engine.quit()
    return {"index": ix.meta, "rows": rows, "totals": totals(rows)}


def totals(rows: list[dict]) -> dict:
    out = {}
    for group in ("owner", "club"):
        g = [r for r in rows if r["set"] == group]
        for key in [f"floor{f}" for f in FLOORS] + ["floor2000_strict"]:
            s = [r[key] for r in g]
            out[f"{group}/{key}"] = {
                "positions": len(s),
                "with_a_game": sum(x["games"] > 0 for x in s),
                "with_a_close_game": sum(x["close"] > 0 for x in s),
                "nearest_median": statistics.median(
                    [x["nearest"] for x in s if x["nearest"] is not None] or [0]
                ),
                "seconds_max": max((x["seconds"] for x in s), default=0),
            }
        if g and "writer" in g[0]:
            out[f"{group}/writer"] = {"kept": sum(len(r["writer"]["kept"]) for r in g),
                                      "dropped": sum(len(r["writer"]["dropped"]) for r in g),
                                      "positions_with_kept": sum(bool(r["writer"]["kept"]) for r in g)}  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("index", type=Path)
    parser.add_argument("queries", type=Path)
    parser.add_argument("--found", type=Path, help="RG-1's found file, for each query's open flag")
    parser.add_argument("--engine")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    queries = json.loads(args.queries.read_text(encoding="utf-8"))
    if args.found:
        flags = {
            q["id"]: q.get("open")
            for q in json.loads(args.found.read_text(encoding="utf-8"))["queries"]
        }
        for q in queries:
            q["open"] = flags.get(q["id"])
    result = measure(Index(args.index), queries, args.engine)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result["totals"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
