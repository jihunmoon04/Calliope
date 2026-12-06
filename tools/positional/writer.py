"""PX-D §4–§5: one request a game, its answer as cards, the recorded facts, the stored file.

    python -m tools.positional.writer GAME_DIR --index INDEX.sqlite [--engine PATH] [--model M]
                                      [--env-file .env] [--dry-run]

GAME_DIR is a game's job directory (`<data>/games/<id>/`, with `result.json` and, when built,
`context.json`). `--dry-run` writes the packet beside the cards' place and sends nothing. Otherwise
the cards go to `GAME_DIR/positional.json` as written (owner, rev. 2: no checks after the answer);
three facts are only recorded with each card for the blind review. One request a position, four at
a time: one request a game made Haiku repeat itself up to its output limit (P1, guide v2).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from tools.positional.index import FLOOR, Index
from tools.positional.packet import (
    Position,
    candidates,
    packet_moves,
    position_text,
    references,
    select,
)

FORMAT = "calliope_positional_v1"
VERSION = 1
GUIDE = "positional_ko_v5"  # v1: few references; v2: restated data; v3: misread relations (P3); v4: relations given, plans over moves; v5: reference moves detailed, whose turn
GUIDE_PATH = Path(__file__).parent / "prompts" / f"{GUIDE}.md"
DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 4_000  # one position's answer; v2's one request a game looped to 16k
PARALLEL = 4
SAN = re.compile(
    r"(?<![A-Za-z0-9])(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8]=[QRBN])[+#]?"
)


def guide() -> str:
    return GUIDE_PATH.read_text(encoding="utf-8")


def _player(h: dict, side: str) -> str:
    rating = h.get(f"{side}_rating")
    return f"{h.get(side, '?')}{f' ({rating})' if rating else ''}"


def prompt(headers: dict, positions: list[Position]) -> str:
    head = (f"Game: White {_player(headers, 'white')} – Black {_player(headers, 'black')}, "
            f"{headers.get('date', '')}. {len(positions)} position(s) to comment.")  # fmt: skip
    return "\n\n".join([head] + [position_text(p) for p in positions])


def parse(text: str) -> list[dict]:
    """The answer's cards; raises ValueError when there is no JSON object with a `cards` list."""

    body = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", body, re.DOTALL)
    if fence:
        body = fence.group(1)
    elif not body.startswith("{"):
        start, end = body.find("{"), body.rfind("}")
        body = body[start : end + 1] if start >= 0 and end > start else body
    doc = json.loads(body)
    cards = doc.get("cards") if isinstance(doc, dict) else None
    if not isinstance(cards, list):
        raise ValueError("no cards list")  # noqa: TRY004 - the caller reads any bad answer as ValueError
    return [c for c in cards if isinstance(c, dict)]


def _surname(name: str) -> str:
    return name.split(",")[0].strip()


def recorded(card: dict, pos: Position) -> dict:
    """§4: what rev. 1's checks would have caught, recorded only."""

    text = card.get("text") or ""
    labels = {f"R{i}" for i in range(1, len(pos.references) + 1)}
    cites = [c for c in card.get("cites") or [] if isinstance(c, str)]
    moves = packet_moves(pos)
    named = [m.group(0).rstrip("+#") for m in SAN.finditer(text)]
    uncited = []
    for i, ref in enumerate(pos.references, 1):
        for side in ("White", "Black"):
            surname = _surname(ref["headers"].get(side, ""))
            if len(surname) >= 3 and surname in text and f"R{i}" not in cites:
                uncited.append(surname)
    return {"cites_unknown": [c for c in cites if c not in labels],
            "san_not_in_packet": sorted({m for m in named if m not in {x.rstrip("+#") for x in moves}}),
            "names_uncited": sorted(set(uncited))}  # fmt: skip


def _reference_out(label: str, ref: dict) -> dict:
    h = ref["headers"]
    return {"label": label, "white": h.get("White"), "black": h.get("Black"), "white_elo": h.get("WhiteElo"),
            "black_elo": h.get("BlackElo"), "white_title": h.get("WhiteTitle"), "black_title": h.get("BlackTitle"),
            "event": h.get("Event"), "year": (h.get("Date") or "")[:4] if (h.get("Date") or "")[:4].isdigit() else None, "result": h.get("Result"),
            "link": h.get("GameURL") or h.get("Site"), "ply": ref["ply"], "distance": ref["distance"]}  # fmt: skip


def own_game(result: dict) -> frozenset:
    """The game's own record in the archive, if it is there: never its own reference (P3)."""

    h = result["game"].get("headers") or {}
    return (
        frozenset({(h.get("white"), h.get("black"), h.get("date"))})
        if h.get("white") and h.get("date")
        else frozenset()
    )


def plan(
    game_dir: Path, ix: Index, engine=None, floor: int = FLOOR
) -> tuple[dict, list[Position], dict]:
    """The game's result, its chosen positions with references, and the selection's log."""

    result = json.loads((game_dir / "result.json").read_text(encoding="utf-8"))
    ctx_path = game_dir / "context.json"
    context = json.loads(ctx_path.read_text(encoding="utf-8")) if ctx_path.exists() else None
    cands = candidates(result, context)
    exclude = own_game(result)
    nearest = {}
    for c in cands:
        found = ix.query(c.fen, floor=floor, exclude=exclude)["references"]
        nearest[c.ply] = found[0]["distance"] if found else None
    chosen = select(cands, nearest)
    for pos in chosen:
        references(ix, pos, engine, floor=floor, exclude=exclude)
    log = {"candidates": [{"ply": c.ply, "nearest": nearest[c.ply]} for c in cands],
           "chosen": [p.ply for p in chosen],
           "dropped": {str(p.ply): [{"game": d["game"], "blunder": d["blunder"]} for d in p.dropped] for p in chosen}}  # fmt: skip
    return result, chosen, log


def write(game_dir: Path, ix: Index, *, engine=None, model: str = DEFAULT_MODEL, dry_run: bool = False,
          client=None) -> dict:  # fmt: skip
    started = time.perf_counter()
    result, chosen, log = plan(game_dir, ix, engine)
    text = prompt(result["game"]["headers"], chosen)
    out = {"format": FORMAT, "version": VERSION,
           "identity": {"index": ix.identity(), "guide": GUIDE, "model": model},
           "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "selection": log}  # fmt: skip
    if dry_run or not chosen:
        out |= {"state": "dry_run" if dry_run else "no_positions", "packet": text, "cards": []}
        return out
    if client is None:
        from tools.rx.claude import Claude

        client = Claude(model, max_tokens=MAX_TOKENS)
    headers = result["game"]["headers"]
    system = guide()

    def one(pos: Position) -> tuple[Position, dict | None, str, str | None]:
        try:
            reply = client.complete([{"role": "system", "content": system},
                                     {"role": "user", "content": prompt(headers, [pos])}], [])  # fmt: skip
        except Exception as error:  # noqa: BLE001 - a failed request leaves its position without a card
            return pos, None, "", f"request: {type(error).__name__}: {error}"
        return pos, reply.usage, reply.message.get("content") or "", None

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        answers = list(pool.map(one, chosen))
    cards, skipped, invalid, usages = [], [], [], []
    for pos, usage, answer, error in answers:
        if usage:
            usages.append(usage)
        if error:
            invalid.append({"ply": pos.ply, "reason": error})
            continue
        try:
            items = parse(answer)
        except ValueError as e:
            invalid.append({"ply": pos.ply, "reason": f"answer: {e}", "finish": (usage or {}).get("finish"),
                            "answer": answer[:2000]})  # fmt: skip
            continue
        item = next(
            (x for x in items if x.get("ply") == pos.ply), items[0] if len(items) == 1 else None
        )
        if item is None:
            invalid.append(
                {"ply": pos.ply, "reason": "no item for the ply", "answer": answer[:2000]}
            )
        elif item.get("skip") is not None or not item.get("text"):
            skipped.append({"ply": pos.ply, "reason": item.get("skip")})
        else:
            cites = [c for c in item.get("cites") or [] if isinstance(c, str)]
            cards.append({"ply": pos.ply, "text": item["text"], "cites": cites,
                          "references": [_reference_out(f"R{i}", r) for i, r in enumerate(pos.references, 1)],
                          "recorded": recorded(item, pos)})  # fmt: skip
    out["usage"] = {"requests": len(usages),
                    "input_tokens": sum(u.get("input_tokens") or 0 for u in usages),
                    "output_tokens": sum(u.get("output_tokens") or 0 for u in usages),
                    "cost": round(sum(u.get("cost") or 0 for u in usages), 6),
                    "finishes": [u.get("finish") for u in usages]}  # fmt: skip
    out |= {"state": "done", "cards": cards, "skipped": skipped, "invalid": invalid,
            "seconds": round(time.perf_counter() - started, 1)}  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("game_dir", type=Path)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--engine")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--out",
        type=Path,
        help="default: GAME_DIR/positional.json (a dry run: positional-packet.md)",
    )
    args = parser.parse_args(argv)
    if args.env_file:
        from tools.rx.model import read_env_file

        read_env_file(args.env_file)
    engine = None
    if args.engine:
        import chess.engine

        engine = chess.engine.SimpleEngine.popen_uci(args.engine)
    try:
        out = write(
            args.game_dir, Index(args.index), engine=engine, model=args.model, dry_run=args.dry_run
        )
    finally:
        if engine:
            engine.quit()
    if args.dry_run:
        path = args.out or args.game_dir / "positional-packet.md"
        path.write_text(out["packet"], encoding="utf-8")
        print(json.dumps(out["selection"], indent=1)[:3000])
        print(f"packet: {path} ({len(out['packet'])} chars)")
        return 0
    path = args.out or args.game_dir / "positional.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    print(json.dumps({k: out.get(k) for k in ("state", "usage", "seconds")}, indent=1))
    print(
        f"cards: {len(out['cards'])}, skipped: {len(out.get('skipped', []))}, invalid: {len(out.get('invalid', []))}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
