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

import chess

from tools.positional.index import FLOOR, Index
from tools.positional.packet import (
    QUERY_K,
    SHOWN,
    Cancelled,
    Position,
    assign,
    candidates,
    packet_moves,
    position_text,
    ref_label,
    select_all,
)

FORMAT = "calliope_positional_v1"
VERSION = 1
GUIDE = "positional_ko_v14"  # v1: few references; v2: restated data; v3: misread relations; v4: relations given; v5: reference plies detailed, turns; v6: every position, one or two sentences; v7: the references' ideas first, the position in broad terms, labels per position; v8: the position from the computed summary, one reference move; v10: the large view only, the references' flows (§25); v12: the position's balance from its features, the references' plans in words without moves (§27); v13: the pawns' symmetry computed (§28); v14: v13's text, the packet's material and flows reworded (§29)
GUIDE_PATH = Path(__file__).parent / "prompts" / f"{GUIDE}.md"
DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 8_000  # one batch's answer; v2's one request a game looped to 16k
PARALLEL = 8  # §19: batches in flight at once
BATCH = 3  # §19: consecutive positions a request, so the writer sees its neighbours; §27: 6 → 3, games crossed between positions
ENGINES = 2  # §19: filter 1 on two engines, each over half the game
EFFORT = "low"  # §19: short cards need little reasoning
MAX_POSITIONS = 150  # §21: a bound on a game's requests (50 batches of 3, about $0.10 on Haiku)
SAN = re.compile(
    r"(?<![A-Za-z0-9])(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8]=[QRBN])[+#]?"
)


def guide() -> str:
    return GUIDE_PATH.read_text(encoding="utf-8")


def prompt(headers: dict, positions: list[Position]) -> str:
    """The batch's positions. The players' names, ratings and date are not sent (§21): the guide
    does not use them. `headers` is kept for the callers."""

    head = f"{len(positions)} position(s) to comment."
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


def own_cites(cites: list, pos: Position) -> list[str]:
    """The cited labels that name this position's references, as stored ("R2"): the packet's
    "P15-R2" (§22), or a bare "R2". Another position's label is not one of them."""

    out = []
    for c in cites:
        if not isinstance(c, str):
            continue
        for i in range(1, len(pos.references) + 1):
            if c.strip() in (ref_label(pos.ply, i), f"R{i}") and f"R{i}" not in out:
                out.append(f"R{i}")
    return out


def recorded(card: dict, pos: Position) -> dict:
    """§4: what rev. 1's checks would have caught, recorded only."""

    text = card.get("text") or ""
    cites = own_cites(card.get("cites") or [], pos)
    unknown = [c for c in card.get("cites") or [] if isinstance(c, str)
               and c.strip() not in {ref_label(pos.ply, i) for i in range(1, len(pos.references) + 1)}
               and c.strip() not in {f"R{i}" for i in range(1, len(pos.references) + 1)}]  # fmt: skip
    moves = packet_moves(pos)
    named = [m.group(0).rstrip("+#") for m in SAN.finditer(text)]
    uncited = []
    for i, ref in enumerate(pos.references, 1):
        for side in ("White", "Black"):
            surname = _surname(ref["headers"].get(side, ""))
            if len(surname) >= 3 and surname in text and f"R{i}" not in cites:
                uncited.append(surname)
    return {"cites_unknown": unknown,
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
    game_dir: Path, ix: Index, engine=None, floor: int = FLOOR, cancel=None
) -> tuple[dict, list[Position], dict]:
    """The game's result, its positions with references, and the selection's log. `engine` is one
    engine, a list of them (filter 1 shares each position's candidates between them) or None (no
    filter 1). `cancel`: an event that stops the run (`Cancelled`)."""

    result = json.loads((game_dir / "result.json").read_text(encoding="utf-8"))
    cands = candidates(result, _context(game_dir, result))
    exclude = own_game(result)
    ucis = [p.get("uci") or chess.Board(p["fen_before"]).parse_san(p["san"]).uci() for p in result["plies"]]
    chosen = select_all(cands)
    capped = len(chosen) > MAX_POSITIONS
    chosen = chosen[:MAX_POSITIONS]
    found = {}
    for c in chosen:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        # the user's own line up to what a reference would show is never a reference (§21)
        found[c.ply] = ix.query(c.fen, floor=floor, exclude=exclude, k=QUERY_K,
                                prefix=tuple(ucis[: c.ply + SHOWN]))["references"]  # fmt: skip
    assign(chosen, found, engine, cancel=cancel)  # one pass in ply order, the engines shared (§21)
    log = {"candidates": [{"ply": c.ply, "nearest": found[c.ply][0]["distance"] if found.get(c.ply) else None}
                          for c in cands],
           "chosen": [p.ply for p in chosen], "capped": capped,
           "dropped": {str(p.ply): [{"game": d["game"], "blunder": d["blunder"]} for d in p.dropped]
                       for p in chosen if p.dropped}}  # fmt: skip
    return result, chosen, log


def _context(game_dir: Path, result: dict) -> dict:
    """The game's context; its opening names made here when `context.json` is not written yet (§21:
    the cards may start before the server's context warm-up, which waits on the tablebase)."""

    path = game_dir / "context.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    from calliope.server.context import opening_marks

    plies = result["plies"]
    boards = [chess.Board(plies[0]["fen_before"])] + [chess.Board(p["fen_after"]) for p in plies] if plies else []
    return {"openings": opening_marks(boards)}


def write(game_dir: Path, ix: Index, *, engine=None, model: str = DEFAULT_MODEL, dry_run: bool = False,
          client=None, cancel=None) -> dict:  # fmt: skip
    """The game's cards. `state`: done; partial (some batches failed: the cards kept, not current);
    failed (every batch failed: no cards, nothing to keep); no_positions; dry_run."""

    started = time.perf_counter()
    result, chosen, log = plan(game_dir, ix, engine, cancel=cancel)
    text = prompt(result["game"]["headers"], chosen)
    out = {"format": FORMAT, "version": VERSION,
           "identity": {"index": ix.identity(), "guide": GUIDE, "model": model},
           "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "selection": log}  # fmt: skip
    if dry_run or not chosen:
        out |= {"state": "dry_run" if dry_run else "no_positions", "packet": text, "cards": []}
        return out
    if client is None:
        from tools.rx.claude import Claude

        # no cache marks: each batch's packet is sent once (§21)
        client = Claude(model, reasoning_effort=EFFORT, max_tokens=MAX_TOKENS, cache=False, cancel_event=cancel)
    headers = result["game"]["headers"]
    system = guide()
    batches = [chosen[i : i + BATCH] for i in range(0, len(chosen), BATCH)]

    def one(batch: list[Position]) -> tuple[list[Position], dict | None, str, str | None]:
        if cancel is not None and cancel.is_set():
            return batch, None, "", "request: cancelled"
        try:
            reply = client.complete([{"role": "system", "content": system},
                                     {"role": "user", "content": prompt(headers, batch)}], [])  # fmt: skip
        except Exception as error:  # noqa: BLE001 - a failed request leaves its positions without cards
            return batch, None, "", f"request: {type(error).__name__}: {error}"
        return batch, reply.usage, reply.message.get("content") or "", None

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        answers = list(pool.map(one, batches))
    cards, skipped, invalid, usages = [], [], [], []
    pairs = []
    for batch, usage, answer, error in answers:
        if usage:
            usages.append(usage)
        if error:
            invalid += [{"ply": pos.ply, "reason": error} for pos in batch]
            continue
        try:
            items = parse(answer)
        except ValueError as e:
            invalid += [{"ply": pos.ply, "reason": f"answer: {e}", "finish": (usage or {}).get("finish"),
                         "answer": answer[:2000]} for pos in batch]  # fmt: skip
            continue
        for pos in batch:
            item = next((x for x in items if type(x.get("ply")) is int and x["ply"] == pos.ply), None)
            if item is None:
                invalid.append({"ply": pos.ply, "reason": "no item for the ply"})
            else:
                pairs.append((pos, item))
    for pos, item in pairs:
        text, cites = item.get("text"), item.get("cites")
        if item.get("skip") is not None or not text:
            skipped.append({"ply": pos.ply, "reason": item.get("skip") if isinstance(item.get("skip"), str) else None})
        elif not isinstance(text, str) or not isinstance(cites, list | None):  # §21: one bad item, not the run
            invalid.append({"ply": pos.ply, "reason": "item: text not a string or cites not a list"})
        else:
            cites = own_cites(cites or [], pos)  # stored as "R2" (§22)
            cards.append({"ply": pos.ply, "text": text, "cites": cites,
                          "references": [_reference_out(f"R{i}", r) for i, r in enumerate(pos.references, 1)],
                          "recorded": recorded(item, pos)})  # fmt: skip
    out["usage"] = {"requests": len(usages),
                    "input_tokens": sum(u.get("input_tokens") or 0 for u in usages),
                    "output_tokens": sum(u.get("output_tokens") or 0 for u in usages),
                    "cost": round(sum(u.get("cost") or 0 for u in usages), 6),
                    "finishes": [u.get("finish") for u in usages]}  # fmt: skip
    failed = [x for x in invalid if x["reason"].startswith(("request", "answer"))]
    state = "failed" if not cards and not skipped and invalid else "partial" if failed else "done"
    out |= {"state": state, "cards": cards, "skipped": skipped, "invalid": invalid,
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

        engine = [chess.engine.SimpleEngine.popen_uci(args.engine) for _ in range(ENGINES)]
    try:
        with Index(args.index) as ix:
            out = write(args.game_dir, ix, engine=engine, model=args.model, dry_run=args.dry_run)
    finally:
        for e in engine or []:
            try:
                e.quit()
            except Exception:  # noqa: BLE001, S110 - the others are still closed
                pass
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
