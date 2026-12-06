"""RG-0: the experiment's numbers and a blind review packet.

    python -m tools.refgames.report FOUND.json --packet PACKET.md --key KEY.json

The numbers compare the nearest references with the random ones of the same material: how often
the reference side's next move is legal in the query position, its loss there (centipawns, capped
at 500), how often it is a good move (a loss of at most 30), and the same for the best of its plan
moves. The packet shows each query position with its six references shuffled and unlabelled; the
key (which were nearest) is written apart.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path

import chess

GOOD = 30
CAP = 500


def _loss(x: int) -> int:
    return max(0, min(CAP, x))


def numbers(data: dict) -> dict:
    out = {}
    for kind in ("near", "random"):
        refs = [r for q in data["queries"] for r in data["found"][q["id"]][kind]]
        nxt = [r["transfer"]["next"] for r in refs if r.get("transfer") and r["transfer"]["next"]]
        plans = [min(_loss(t["loss"]) for t in r["transfer"]["plan"]) for r in refs
                 if r.get("transfer") and r["transfer"]["plan"]]  # fmt: skip
        out[kind] = {
            "references": len(refs),
            "next_legal": len(nxt),
            "next_loss_mean": round(statistics.mean(_loss(t["loss"]) for t in nxt), 1) if nxt else None,
            "next_good": sum(_loss(t["loss"]) <= GOOD for t in nxt),
            "plan_any": len(plans),
            "plan_best_mean": round(statistics.mean(plans), 1) if plans else None,
            "plan_good": sum(p <= GOOD for p in plans),
            "distance_mean": round(statistics.mean(r["distance"] for r in refs), 1) if refs else None,
        }
    played = [_loss(q["engine"]["played_loss"]) for q in data["queries"] if q.get("engine")]
    out["played"] = {"loss_mean": round(statistics.mean(played), 1) if played else None,
                     "good": sum(p <= GOOD for p in played), "of": len(played)}  # fmt: skip
    return out


def numbers_rg1(data: dict) -> dict:
    """RG-1: per query set, open or decided, how many positions got a reference that stands (its
    side's move within four turns loses at most the gate in the query position), and how often the
    random references of the same material would have passed the same check."""

    out = {}
    for q in data["queries"]:
        f = data["found"][q["id"]]
        key = f"{q.get('set', 'all')}/{'open' if q.get('open') else 'decided'}"
        row = out.setdefault(key, {"positions": 0, "with_candidates": 0, "with_reference": 0, "references": 0,
                                   "random_refs": 0, "random_pass": 0, "cited_loss": []})  # fmt: skip
        row["positions"] += 1
        row["with_candidates"] += bool(f["near"])
        row["with_reference"] += bool(f.get("accepted"))
        row["references"] += len(f.get("accepted", []))
        row["cited_loss"] += [max(0, r["transfer"]["cited"]["loss"]) for r in f.get("accepted", [])]
        row["random_refs"] += len(f["random"])
        row["random_pass"] += sum(bool(r.get("transfer", {}).get("cited")) for r in f["random"])
    for row in out.values():
        losses = row.pop("cited_loss")
        row["cited_loss_mean"] = round(statistics.mean(losses), 1) if losses else None
    return out


def _who(h: dict) -> str:
    def one(side: str) -> str:
        title = h.get(f"{side}Title", "")
        return f"{(title + ' ') if title else ''}{h.get(side, '?')} ({h.get(side + 'Elo', '?')})"

    return f"{one('White')} – {one('Black')}, {h.get('Event', '?')} {h.get('Date', '')[:4]}, {h.get('Result', '')}"


def packet(data: dict, seed: int, min_pieces: int = 0) -> tuple[str, dict]:
    rng = random.Random(seed)
    lines = ["# Reference games, blind packet", "",
             "Each position is from a real game (a 750-rated player's or a club player's), before the move that player chose. Under it are six "
             "positions from real tournament games, shuffled, with the same side to move and the same material. "
             "For each reference, say whether it shows a plan or idea a club player could use in the query "
             "position (yes / weak / no), and whether a difference between the two positions makes that idea "
             "wrong there (name it). Use an engine or a board if you like.", ""]  # fmt: skip
    key = {}
    for q in data["queries"]:
        f = data["found"][q["id"]]
        shown = f["accepted"] if "accepted" in f else f["near"]  # RG-1: the references that stand
        if "accepted" in f and not shown:
            continue
        if chess.popcount(chess.Board(q["fen"]).occupied) < min_pieces:  # tablebase territory
            continue
        refs = [("near", r) for r in shown] + [("random", r) for r in f["random"]]
        rng.shuffle(refs)
        board = chess.Board(q["fen"])
        lines += [f"## {q['id']}: {'White' if board.turn else 'Black'} to move", "",
                  f"FEN `{q['fen']}`", "", "```", str(board), "```", "",
                  f"The player chose {q['san']}.", ""]  # fmt: skip
        key[q["id"]] = {}
        for i, (kind, r) in enumerate(refs, 1):
            label = f"{q['id']}-R{i}"
            key[q["id"]][label] = kind
            rb = chess.Board(r["fen"])
            lines += [f"### {label}", "", _who(r["headers"]), "", f"FEN `{r['fen']}`", "", "```", str(rb), "```", "",
                      f"What followed: {' '.join(r['ahead'])}", f"Link: {r['headers'].get('GameURL', '')}", ""]  # fmt: skip
    return "\n".join(lines), key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("found", type=Path)
    parser.add_argument("--packet", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--min-pieces", type=int, default=0, help="leave out positions with fewer pieces")
    args = parser.parse_args(argv)
    data = json.loads(args.found.read_text(encoding="utf-8"))
    rg1 = any("accepted" in f for f in data["found"].values())
    print(json.dumps(numbers_rg1(data) if rg1 else numbers(data), indent=1))
    for q in data["queries"]:
        f = data["found"][q["id"]]
        if rg1:
            acc = " | ".join(f"d={r['distance']:.1f} {r['transfer']['cited']['move']}:{r['transfer']['cited']['loss']}"
                             for r in f.get("accepted", []))  # fmt: skip
            print(f"{q['id']:12} {q['san']:6} open={q.get('open')!s:5} seen={f['seen']:7} near={len(f['near'])} accepted: {acc}")
            continue
        near = " | ".join(
            f"d={r['distance']:.1f} next={r['transfer']['next']['move'] + ':' + str(r['transfer']['next']['loss']) if r.get('transfer') and r['transfer']['next'] else '-'}"
            for r in f["near"])  # fmt: skip
        print(f"{q['id']:6} {q['san']:6} played_loss={q.get('engine', {}).get('played_loss')} seen={f['seen']:6}  near: {near}")
    if args.packet:
        text, key = packet(data, args.seed, args.min_pieces)
        args.packet.write_text(text, encoding="utf-8")
        args.key.write_text(json.dumps(key, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
