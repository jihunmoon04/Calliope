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


def _who(h: dict) -> str:
    def one(side: str) -> str:
        title = h.get(f"{side}Title", "")
        return f"{(title + ' ') if title else ''}{h.get(side, '?')} ({h.get(side + 'Elo', '?')})"

    return f"{one('White')} – {one('Black')}, {h.get('Event', '?')} {h.get('Date', '')[:4]}, {h.get('Result', '')}"


def packet(data: dict, seed: int) -> tuple[str, dict]:
    rng = random.Random(seed)
    lines = ["# Reference games, blind packet", "",
             "Each position is from a 750-rated player's game, before the move they chose. Under it are six "
             "positions from real tournament games, shuffled, with the same side to move and the same material. "
             "For each reference, say whether it shows a plan or idea a club player could use in the query "
             "position (yes / weak / no), and whether a difference between the two positions makes that idea "
             "wrong there (name it). Use an engine or a board if you like.", ""]  # fmt: skip
    key = {}
    for q in data["queries"]:
        refs = [("near", r) for r in data["found"][q["id"]]["near"]] + [("random", r) for r in data["found"][q["id"]]["random"]]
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
    args = parser.parse_args(argv)
    data = json.loads(args.found.read_text(encoding="utf-8"))
    print(json.dumps(numbers(data), indent=1))
    for q in data["queries"]:
        f = data["found"][q["id"]]
        near = " | ".join(
            f"d={r['distance']:.1f} next={r['transfer']['next']['move'] + ':' + str(r['transfer']['next']['loss']) if r.get('transfer') and r['transfer']['next'] else '-'}"
            for r in f["near"])  # fmt: skip
        print(f"{q['id']:6} {q['san']:6} played_loss={q.get('engine', {}).get('played_loss')} seen={f['seen']:6}  near: {near}")
    if args.packet:
        text, key = packet(data, args.seed)
        args.packet.write_text(text, encoding="utf-8")
        args.key.write_text(json.dumps(key, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
