"""PX-D P3 (§8): the blind review's packet and its scoring.

    python -m tools.positional.review packet GAME_DIR [GAME_DIR ...] --index INDEX
                                      --packet PACKET.md --key KEY.json [--seed 7]
    python -m tools.positional.review score KEY.json RATINGS.json [RATINGS.json ...]

The packet shows each card, shuffled across games and unlabelled, with the packet its writer read
(its positions rebuilt from the game's analysis, its references found again in the index as the card
kept them, so the engine's filter is not run twice) and its sentences numbered. The key names each card's game and ply. A rater answers,
per card: the wrong sentences (`board` for a wrong reading of the position, `invented` for a game,
move or player not in the packet), each cited reference's fit (yes, weak or no), and whether the
card reads as a prescription or as commentary on the player's next moves.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

SENTENCE = re.compile(r"(?<=[.!?])\s+")
PASS_WRONG = 10.0  # §8: at most this many wrong sentences in 100
PASS_YES = 0.5  # §8: at least half the cited references rated yes by at least one rater


GLUE = re.compile(r"(?:^|[\s(])(?:\d+\.+|[A-Z]\.)$|(?:[a-h][1-8](?:=[QRBN])?|O-O(?:-O)?)[+#]?[!?]+$")


def sentences(text: str) -> list[str]:
    """As the viewer's `pxSentences` (§21): not split after a move number, an initial or a move's
    ! and ?."""

    out: list[str] = []
    for part in (s.strip() for s in SENTENCE.split(text.strip())):
        if not part:
            continue
        if out and GLUE.search(out[-1]):
            out[-1] += " " + part
        else:
            out.append(part)
    return out


def packet(game_dirs: list[Path], index: Path, seed: int = 7) -> tuple[str, dict]:
    from tools.positional.index import Index
    from tools.positional.packet import QUERY_K, SHOWN, position_text
    from tools.positional.writer import own_game, plan

    items = []
    for game_dir in game_dirs:
        stored = json.loads((game_dir / "positional.json").read_text(encoding="utf-8"))
        ix = Index(index)
        result, chosen, _ = plan(
            game_dir, ix, None
        )  # the positions; their references come from the card
        by_ply = {p.ply: p for p in chosen}
        exclude = own_game(result)
        for card in stored["cards"]:
            pos = by_ply.get(card["ply"])
            if pos is None:
                raise SystemExit(f"{game_dir.name} ply {card['ply']}: not a chosen position")
            # the writer's own search (§19), with its own-line rule (§21)
            ucis = [p.get("uci") for p in result["plies"]]
            prefix = tuple(ucis[: pos.ply + SHOWN]) if all(ucis) else None
            found = ix.query(pos.fen, k=QUERY_K, exclude=exclude, prefix=prefix)["references"]
            refs = []
            older = None  # a card written before §21–§22: its search kept engine games and the own line
            for r in card["references"]:
                match = [f for f in found if f["ply"] == r["ply"] and f["headers"].get("White") == r["white"]
                         and f["headers"].get("Black") == r["black"]]  # fmt: skip
                if not match:
                    older = older or ix.query(pos.fen, k=3 * QUERY_K, exclude=exclude, engines=True)["references"]
                    match = [f for f in older if f["ply"] == r["ply"] and f["headers"].get("White") == r["white"]
                             and f["headers"].get("Black") == r["black"]]  # fmt: skip
                if not match:  # dropped from every search now (a lower rated copy of a line): by name
                    match = [{"game": g, "ply": r["ply"], "distance": r["distance"], "stage": "lookup", "elo": elo,
                              "headers": h, "moves": moves}
                             for g, elo, h, moves in ix.lookup(r["white"], r["black"], r.get("link"))[:1]]  # fmt: skip
                if not match:
                    raise SystemExit(
                        f"{game_dir.name} ply {card['ply']}: reference {r['label']} not found again"
                    )
                refs.append(match[0])
            pos.references = refs
            items.append((game_dir.name, card, position_text(pos)))
    random.Random(seed).shuffle(items)
    lines = ["# Positional cards, blind review packet", "",
             ("Each card below was written by a model for one position of a real game, from the packet shown "
              "with it (the position, its computed features, and up to five reference games with what followed in "
              "them). The card's sentences are numbered."), ""]  # fmt: skip
    key = {}
    for i, (game, card, text) in enumerate(items, 1):
        cid = f"C{i:0{max(2, len(str(len(items))))}d}"  # C01, or C001 past 99 cards
        # the labels as the packet shows them (§22: "P15-R2"); a stored card cites "R2"
        cites = [f"P{card['ply']}-{c}" if not c.startswith("P") else c for c in card["cites"]]
        key[cid] = {"game": game, "ply": card["ply"], "cites": cites,
                    "sentences": len(sentences(card["text"]))}  # fmt: skip
        numbered = "\n".join(f"S{j}. {s}" for j, s in enumerate(sentences(card["text"]), 1))
        lines += [f"# {cid}", "", "## The card", "", numbered, "",
                  f"Cited references: {', '.join(cites) or 'none'}", "",
                  "## The packet the writer read", "", text.replace("\n## ", "\n### ").replace("## Position", "### Position"),
                  "", "---", ""]  # fmt: skip
    return "\n".join(lines), key


def score(key: dict, ratings: dict) -> dict:
    total = wrong = board = invented = 0
    refs = {"yes": 0, "weak": 0, "no": 0, "missing": 0}
    prescription = 0
    useful = {"yes": 0, "some": 0, "no": 0, "missing": 0}  # §22: whether the card tells the reader anything
    level = {"strategic": 0, "mixed": 0, "tactical": 0, "missing": 0}  # §25: the large view or the moment's tactics
    for cid, k in key.items():
        r = ratings.get(cid) or {}
        total += k["sentences"]
        bad = {w.get("s") for w in r.get("wrong") or [] if isinstance(w, dict)}
        wrong += len(bad)
        board += sum(
            1 for w in r.get("wrong") or [] if isinstance(w, dict) and w.get("kind") == "board"
        )
        invented += sum(
            1 for w in r.get("wrong") or [] if isinstance(w, dict) and w.get("kind") == "invented"
        )
        for label in k["cites"]:
            refs[str(((r.get("refs") or {}).get(label) or {}).get("rating", "missing")).lower()] = (
                refs.get(
                    str(((r.get("refs") or {}).get(label) or {}).get("rating", "missing")).lower(),
                    0,
                )
                + 1
            )
        prescription += str(r.get("prescription", "")).lower() == "yes"
        u = str(r.get("useful", "missing")).lower()
        useful[u if u in useful else "missing"] += 1
        lv = str(r.get("level", "missing")).lower()
        level[lv if lv in level else "missing"] += 1
    return {"cards": len(key), "sentences": total, "wrong_sentences": wrong,
            "wrong_per_100": round(100 * wrong / total, 1) if total else None, "board": board, "invented": invented,
            "cited_refs": refs, "prescription_cards": prescription, "useful": useful, "level": level}  # fmt: skip


def combined(key: dict, all_ratings: list[dict]) -> dict:
    """§8's pass mark over the raters together."""

    cited = yes_any = both_prescription = 0
    for cid, k in key.items():
        rs = [r.get(cid) or {} for r in all_ratings]
        for label in k["cites"]:
            cited += 1
            yes_any += any(
                str(((r.get("refs") or {}).get(label) or {}).get("rating", "")).lower() == "yes"
                for r in rs
            )
        both_prescription += all(str(r.get("prescription", "")).lower() == "yes" for r in rs)
    per = [score(key, r)["wrong_per_100"] or 0 for r in all_ratings]
    return {"wrong_per_100_by_rater": per, "cited": cited, "cited_yes_by_any": yes_any,
            "cards_prescription_by_all": both_prescription,
            "pass": {"wrong": all(p <= PASS_WRONG for p in per), "yes": cited and yes_any / cited >= PASS_YES,
                     "prescription": both_prescription == 0}}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("packet")
    p.add_argument("game_dirs", nargs="+", type=Path)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--packet", type=Path, required=True)
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("score")
    s.add_argument("key", type=Path)
    s.add_argument("ratings", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.command == "packet":
        text, key = packet(args.game_dirs, args.index, args.seed)
        args.packet.write_text(text, encoding="utf-8")
        args.key.write_text(json.dumps(key, indent=1), encoding="utf-8")
        print(f"{len(key)} cards, {sum(k['sentences'] for k in key.values())} sentences")
        return 0
    key = json.loads(args.key.read_text(encoding="utf-8"))
    all_ratings = []
    for path in args.ratings:
        ratings = json.loads(path.read_text(encoding="utf-8"))
        all_ratings.append(ratings)
        print(path.name, json.dumps(score(key, ratings), indent=1))
    print("combined", json.dumps(combined(key, all_ratings), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
