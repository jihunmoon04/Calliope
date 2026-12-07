"""PX-D §2 and §4: which positions of a game get a card, and the packet the writer reads.

A position is the board after a ply. The packet holds what is known at that position: the board,
the move that led to it, the stored analysis's evaluation and best move there, the pawn structure
(`pawns_v1` of the fact engine), the kings, the material, the opening name, and up to five
reference games with their differences from it. Nothing of the game after the position is in it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import chess

from calliope.facts.families.pawns import PawnsFamily
from tools.positional.index import FLOOR, Index, reference_board

BOOK_NEAR = 8  # plies after the book's end in which the opening is still named (§4)
MIN_PIECES = 8  # §2: below it, the tablebase lines speak
DECIDED_CP = 500  # §2: beyond ±5.00 the game is decided
SPACING = 8  # §2: plies between cards
MAX_CARDS = 10
WRITER_REFS = 5
SHOWN = 10  # plies of a reference shown after its position
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
         chess.QUEEN: "queen", chess.KING: "king"}  # fmt: skip


@dataclass
class Position:
    ply: int
    fen: str
    san: str  # the move that led to it, numbered
    evaluation: dict | None  # {"cp": white's view} or {"mate": n}
    best: str | None  # the engine's best move in it (SAN)
    opening: dict | None  # {"eco", "name", "ply", "in_book": bool}
    references: list[dict] = field(default_factory=list)
    dropped: list[dict] = field(default_factory=list)  # filter 1's drops
    first: bool = False  # the first out-of-book card
    castled: dict = field(default_factory=dict)  # §23: {"White": "7.O-O", …}, from the game's own moves


def numbered(board_before: chess.Board, san: str) -> str:
    n = board_before.fullmove_number
    return f"{n}.{san}" if board_before.turn == chess.WHITE else f"{n}...{san}"


def line_san(board: chess.Board, ucis: list[str]) -> str:
    out, b = [], board.copy(stack=False)
    for i, uci in enumerate(ucis):
        move = chess.Move.from_uci(uci)
        san = b.san(move)
        if b.turn == chess.WHITE:
            out.append(f"{b.fullmove_number}.{san}")
        elif i == 0:
            out.append(f"{b.fullmove_number}...{san}")
        else:
            out.append(san)
        b.push(move)
    return " ".join(out)


def line_detailed(board: chess.Board, ucis: list[str]) -> tuple[str, chess.Board]:
    """PX-D §17: a reference's plies one a line, each with the piece that moved, its squares and
    what it took: "16...Qc5 (Black queen d8→c5)". Also the board after them."""

    out, b = [], board.copy(stack=False)
    for uci in ucis:
        move = chess.Move.from_uci(uci)
        piece = b.piece_at(move.from_square)
        side = "White" if piece.color == chess.WHITE else "Black"
        num = f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}..."
        what = f"{side} {NAMES[piece.piece_type]} {chess.square_name(move.from_square)}→{chess.square_name(move.to_square)}"
        if b.is_castling(move):
            what = f"{side} castles {'kingside' if chess.square_file(move.to_square) > 4 else 'queenside'}"
        taken = b.piece_at(move.to_square) or (b.piece_at(chess.square(chess.square_file(move.to_square),
                                                                       chess.square_rank(move.from_square)))
                                               if b.is_en_passant(move) else None)  # fmt: skip
        if taken is not None and not b.is_castling(move):
            what += f", takes the {NAMES[taken.piece_type]}"
        if move.promotion:
            what += f", promotes to a {NAMES[move.promotion]}"
        if b.gives_check(move):  # §23: "a series of checks" was read into quiet moves
            what += ", checkmate" if _mates(b, move) else ", check"
        out.append(f"  {num}{b.san(move)} ({what})")
        b.push(move)
    return "\n".join(out), b


def _mates(board: chess.Board, move: chess.Move) -> bool:
    after = board.copy(stack=False)
    after.push(move)
    return after.is_checkmate()


def _book(context: dict | None) -> tuple[int, list[dict]]:
    openings = sorted((context or {}).get("openings") or [], key=lambda o: o["ply"])
    return (openings[-1]["ply"] if openings else 0), openings


def _eval(ply: dict) -> dict | None:
    return ((ply.get("evaluation") or {}).get("played")) or None


def candidates(result: dict, context: dict | None) -> list[Position]:
    """Every position after the book's end that §2's material and decision rules allow."""

    book_end, openings = _book(context)
    plies = result["plies"]
    out = []
    castled: dict[str, str] = {}
    for i, p in enumerate(plies):
        n = p["ply"]
        if p["san"].rstrip("+#") in ("O-O", "O-O-O"):  # §23: how each side castled, so far
            side = "White" if chess.Board(p["fen_before"]).turn == chess.WHITE else "Black"
            castled.setdefault(side, numbered(chess.Board(p["fen_before"]), p["san"]))
        if n <= book_end:
            continue
        board = chess.Board(p["fen_after"])
        if chess.popcount(board.occupied) < MIN_PIECES or board.is_game_over():
            continue
        ev = _eval(p)
        if ev is None or "mate" in ev or abs(ev.get("cp", 0)) > DECIDED_CP:
            continue
        nxt = plies[i + 1] if i + 1 < len(plies) else None
        best = ((nxt or {}).get("evaluation") or {}).get("best_move") or {}
        named = [o for o in openings if o["ply"] <= n]
        opening = None
        if named:
            last = named[-1]
            opening = {"eco": last["eco"], "name": last["name"], "ply": last["ply"],
                       "in_book": n - book_end <= BOOK_NEAR}  # fmt: skip
        out.append(Position(ply=n, fen=p["fen_after"], san=numbered(chess.Board(p["fen_before"]), p["san"]),
                            evaluation=ev, best=best.get("san"), opening=opening, castled=dict(castled)))  # fmt: skip
    return out


def select(cands: list[Position], nearest: dict[int, float | None]) -> list[Position]:
    """§2: the first position out of book, then in each window of `SPACING` plies after the last
    card the one with the nearest reference (ties to the earlier), at most `MAX_CARDS`."""

    if not cands:
        return []
    chosen = [cands[0]]
    cands[0].first = True
    rest = [c for c in cands[1:] if nearest.get(c.ply) is not None]
    while len(chosen) < MAX_CARDS:
        start = chosen[-1].ply + SPACING
        window = [c for c in rest if start <= c.ply < start + SPACING]
        if not window:
            later = [c for c in rest if c.ply >= start]
            if not later:
                break
            window = [c for c in later if c.ply < later[0].ply + SPACING]
        chosen.append(min(window, key=lambda c: (nearest[c.ply], c.ply)))
    return chosen


RECENT = 8  # §19: a reference game given to a position is not given again within this many plies
QUERY_K = (
    20  # §19: the nearest games asked for each position, enough after the repeats are left out
)


def select_all(cands: list[Position]) -> list[Position]:
    """§19 (the owner, 2026-12-07): every position §2's rules allow, the first out of book marked."""

    if cands:
        cands[0].first = True
    return list(cands)


class Cancelled(Exception):
    """A run stopped from outside (the server shutting down)."""


def _verdicts(engines: list, refs: list[dict], cache: dict) -> None:
    """Filter 1 on the references not yet judged, shared out over the engines, into `cache`."""

    from tools.positional.filters import blunder

    todo = [r for r in refs if (r["game"], r["ply"]) not in cache]
    if not todo:
        return
    if len(engines) == 1 or len(todo) == 1:
        for r in todo:
            cache[(r["game"], r["ply"])] = blunder(engines[0], r)
        return
    from concurrent.futures import ThreadPoolExecutor

    shares = [todo[i :: len(engines)] for i in range(len(engines))]

    def run(pair):
        engine, share = pair
        return [((r["game"], r["ply"]), blunder(engine, r)) for r in share]

    with ThreadPoolExecutor(max_workers=len(engines)) as pool:
        for part in pool.map(run, zip(engines, shares, strict=False)):
            cache.update(part)


def assign(positions: list[Position], found: dict[int, list[dict]], engine=None, cache: dict | None = None,
           cancel=None) -> None:  # fmt: skip
    """§19: each position's references from its nearest games, in ply order. A game given to a
    position within `RECENT` plies before is passed over, so neighbouring cards do not cite the same
    game; filter 1's verdicts are kept by (game, ply). `engine` is one engine or a list: one pass in
    ply order, each position's candidates judged at once over the engines (§21: two halves of the
    game kept two repeat maps)."""

    engines = engine if isinstance(engine, list) else ([engine] if engine is not None else [])
    cache = {} if cache is None else cache
    recent: dict[int, int] = {}
    for pos in positions:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        open_ = [r for r in found.get(pos.ply, [])
                 if recent.get(r["game"]) is None or pos.ply - recent[r["game"]] >= RECENT]  # fmt: skip
        while open_ and len(pos.references) < WRITER_REFS:
            take, open_ = open_[: WRITER_REFS - len(pos.references)], open_[WRITER_REFS - len(pos.references) :]
            if engines:
                _verdicts(engines, take, cache)
            for ref in take:
                b = cache.get((ref["game"], ref["ply"])) if engines else None
                (pos.dropped if b else pos.references).append({**ref, **({"blunder": b} if b else {})})
        for ref in pos.references:
            recent[ref["game"]] = pos.ply


def references(
    ix: Index, pos: Position, engine=None, *, floor: int = FLOOR, exclude=frozenset()
) -> None:
    """The nearest games after §3.3's filters, at most `WRITER_REFS`, onto `pos`."""

    from tools.positional.filters import blunder

    found = ix.query(pos.fen, floor=floor, exclude=exclude)
    for ref in found["references"]:
        if len(pos.references) >= WRITER_REFS:
            break
        b = blunder(engine, ref) if engine is not None else None
        (pos.dropped if b else pos.references).append({**ref, **({"blunder": b} if b else {})})


# --- the packet's text ---


def board_text(board: chess.Board) -> str:
    rows = []
    for rank in range(7, -1, -1):
        cells = []
        for file in range(8):
            piece = board.piece_at(chess.square(file, rank))
            cells.append(piece.symbol() if piece else ".")
        rows.append(f"{rank + 1} " + " ".join(cells))
    rows.append("  a b c d e f g h")
    return "\n".join(rows)


def _squares(bb: int) -> str:
    return ", ".join(chess.square_name(s) for s in chess.scan_forward(bb)) or "-"


def _material(board: chess.Board) -> str:
    parts = []
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        pieces = []
        for t in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
            n = len(board.pieces(t, color))
            if n:
                pieces.append(f"{n} {NAMES[t]}{'s' if n > 1 else ''}")
        points = sum(v * len(board.pieces(t, color)) for t, v in VALUE.items())
        parts.append(f"{name}: {', '.join(pieces) or 'king only'} ({points} points)")
    return "; ".join(parts)


def structure(board: chess.Board) -> str:
    """The pawn structure (`pawns_v1`), the kings and the material, as lines."""

    facts = PawnsFamily().compute(SimpleNamespace(board=board))
    lines = []
    for color, name in (("white", "White"), ("black", "Black")):
        own = [p for p in facts.pawns if p.color == color]
        flags = []
        for flag in ("isolated", "doubled", "backward", "passed"):
            squares = [p.square for p in own if getattr(p, flag)]
            if squares:
                flags.append(f"{flag}: {', '.join(squares)}")
        islands = getattr(facts.islands, color)
        lines.append(f"{name} pawns: {', '.join(p.square for p in own) or '-'}; {len(islands)} island(s)"
                     + (f"; {'; '.join(flags)}" if flags else ""))  # fmt: skip
    files = {"open": [], "half_open_white": [], "half_open_black": []}
    for f in facts.files:
        if f.white_pawns == 0 and f.black_pawns == 0:
            files["open"].append(f.file)
        elif f.white_pawns == 0:
            files["half_open_white"].append(f.file)  # no white pawn: half-open for White
        elif f.black_pawns == 0:
            files["half_open_black"].append(f.file)
    lines.append(f"Open files: {', '.join(files['open']) or '-'}; half-open for White (no white pawn): "
                 f"{', '.join(files['half_open_white']) or '-'}; half-open for Black: "
                 f"{', '.join(files['half_open_black']) or '-'}")  # fmt: skip
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        king = board.king(color)
        file, rank = chess.square_file(king), chess.square_rank(king)
        step = 1 if color == chess.WHITE else -1
        shield = [chess.square(f, rank + step * k) for k in (1, 2) for f in (file - 1, file, file + 1)
                  if 0 <= f < 8 and 0 <= rank + step * k < 8]  # fmt: skip
        own = [
            s for s in shield if board.piece_type_at(s) == chess.PAWN and board.color_at(s) == color
        ]
        rights = []
        if board.has_kingside_castling_rights(color):
            rights.append("O-O")
        if board.has_queenside_castling_rights(color):
            rights.append("O-O-O")
        lines.append(f"{name} king: {chess.square_name(king)}; pawns in front of it: "
                     f"{', '.join(chess.square_name(s) for s in own) or 'none'}; castling: {' and '.join(rights) or 'none'}")  # fmt: skip
    lines.append(f"Material: {_material(board)}")
    return "\n".join(lines)


def differences(query: chess.Board, ref: chess.Board) -> str:
    """What differs between the user's position and a reference's, square by square."""

    out = []
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        for t in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING):
            here = int(query.pieces_mask(t, color))
            there = int(ref.pieces_mask(t, color))
            if here != there:
                out.append(f"{name} {NAMES[t]}s: here {_squares(here)}; there {_squares(there)}")
        for side, has in (("O-O", chess.Board.has_kingside_castling_rights),
                          ("O-O-O", chess.Board.has_queenside_castling_rights)):  # fmt: skip
            if has(query, color) != has(ref, color):
                out.append(f"{name} {side} right: here {'yes' if has(query, color) else 'no'}; "
                           f"there {'yes' if has(ref, color) else 'no'}")  # fmt: skip
    return "\n".join(f"- {line}" for line in out) or "- none: the same position"


def _who(h: dict, side: str) -> str:
    title = h.get(f"{side}Title", "")
    return f"{(title + ' ') if title else ''}{h.get(side, '?')} ({h.get(side + 'Elo', '?')})"


def _year(h: dict) -> str:
    year = (h.get("Date") or "")[:4]
    return year if year.isdigit() else "year not given"


def reference_text(label: str, query: chess.Board, ref: dict) -> str:
    h = ref["headers"]
    board = reference_board(ref)
    shown = ref["moves"][ref["ply"] : ref["ply"] + SHOWN]
    follow, after = line_detailed(board, shown)
    more = len(ref["moves"]) > ref["ply"] + len(shown)
    return "\n".join([
        f"### {label}: {_who(h, 'White')} – {_who(h, 'Black')}",
        f"Event: {h.get('Event', '?')}, {_year(h)}. Result: {h.get('Result', '?')}. Distance: {ref['distance']}",
        (f"Its position (after its move {board.fullmove_number - (1 if board.turn == chess.WHITE else 0)}, "
         f"{'White' if board.turn else 'Black'} to move): FEN {board.fen()}"),
        board_text(board),
        "Differences from the position (here = the user's game, there = this game):",
        differences(query, board),
        f"What followed in that game, move by move ({len(shown)} plies):",
        follow,
        (f"Its board after these plies ({'White' if after.turn else 'Black'} to move): FEN {after.fen()}"),
        board_text(after),
        ("The game went on after these plies; nothing after them is shown." if more
         else f"The game ended here ({h.get('Result', '?')})."),
        f"Link: {h.get('GameURL') or h.get('Site', '')}",
    ])  # fmt: skip


def _eval_text(ev: dict | None) -> str:
    if not ev:
        return "unknown"
    cp = ev.get("cp", 0)
    side = "White" if cp > 0 else "Black"
    if abs(cp) < 30:
        return f"{cp / 100:+.2f} (about equal)"
    return f"{cp / 100:+.2f} from White's view ({side} is better)"


LETTER = {
    chess.PAWN: "",
    chess.KNIGHT: "N",
    chess.BISHOP: "B",
    chess.ROOK: "R",
    chess.QUEEN: "Q",
    chess.KING: "K",
}


def _tag(board: chess.Board, square: int) -> str:
    """ "White Ne2", "Black pawn d5"."""

    piece = board.piece_at(square)
    side = "White" if piece.color == chess.WHITE else "Black"
    name = chess.square_name(square)
    return (
        f"{side} pawn {name}"
        if piece.piece_type == chess.PAWN
        else f"{side} {LETTER[piece.piece_type]}{name}"
    )


def _short(board: chess.Board, squares) -> str:
    out = []
    for sq in squares:
        piece = board.piece_at(sq)
        name = chess.square_name(sq)
        out.append(
            f"pawn {name}"
            if piece.piece_type == chess.PAWN
            else f"{LETTER[piece.piece_type]}{name}"
        )
    return ", ".join(out) or "nothing"


def _en_passant(board: chess.Board) -> dict[int, set[int]]:
    """The pawn that can be taken en passant, and the pawns that can take it (legally)."""

    out: dict[int, set[int]] = {}
    for move in board.legal_moves:
        if board.is_en_passant(move):
            victim = move.to_square + (-8 if board.turn == chess.WHITE else 8)
            out.setdefault(victim, set()).add(move.from_square)
    return out


def _attackers(board: chess.Board, attackers, target: int, defenders, passant: dict) -> str:
    """The attackers, each marked when it cannot take: pinned off the line, a king on a defended
    piece, or en passant (§21)."""

    out = []
    for a in attackers:
        piece = board.piece_at(a)
        name = "pawn " + chess.square_name(a) if piece.piece_type == chess.PAWN else \
            f"{LETTER[piece.piece_type]}{chess.square_name(a)}"  # fmt: skip
        if a in passant.get(target, set()):
            name += " (en passant)"
        elif piece.piece_type == chess.KING and defenders:
            name += " (cannot take: defended)"
        elif board.is_pinned(piece.color, a) and not board.pin(piece.color, a) & chess.BB_SQUARES[target]:
            name += " (pinned: cannot take)"
        out.append(name)
    return ", ".join(out) or "nothing"


def relations(board: chess.Board) -> str:
    """PX-D §16: what the board's geometry settles, computed so that the writer need not work it out
    (P3's wrong sentences were misread attacks and defences): every piece or pawn under attack with
    its attackers and defenders, the undefended pieces and pawns, the pinned ones, each piece's reach,
    the kings' squares, and a check."""

    lines = []
    attacked, loose = [], []
    passant = _en_passant(board)
    for sq, piece in sorted(board.piece_map().items()):
        if piece.piece_type == chess.KING:
            continue
        enemy = sorted(set(board.attackers(not piece.color, sq)) | passant.get(sq, set()))
        own = list(board.attackers(piece.color, sq))
        if enemy:
            attacked.append(f"- {_tag(board, sq)}: attacked by {_attackers(board, enemy, sq, own, passant)}; "
                            f"defended by {_short(board, own)}")  # fmt: skip
        if not own:
            loose.append(_tag(board, sq))
    mover = "White" if board.turn == chess.WHITE else "Black"
    lines.append(
        f"{mover} is to move: {mover}'s next move comes first; a {'Black' if board.turn else 'White'} "
        f"piece that is attacked can be taken before {'Black' if board.turn else 'White'} moves it."
    )
    lines.append("Pieces and pawns under attack (an attacker that cannot take is marked):")
    lines += attacked or ["- none"]
    lines.append(f"Pieces and pawns that nothing defends: {', '.join(loose) or 'none'}")
    pinned = [_tag(board, sq) for sq, piece in sorted(board.piece_map().items())
              if piece.piece_type != chess.KING and board.is_pinned(piece.color, sq)]  # fmt: skip
    lines.append(f"Pinned to their own king: {', '.join(pinned) or 'none'}")
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        reach = []
        for sq in board.pieces(chess.KNIGHT, color) | board.pieces(chess.BISHOP, color) | \
                board.pieces(chess.ROOK, color) | board.pieces(chess.QUEEN, color):  # fmt: skip
            pinned_ = board.is_pinned(color, sq)
            # a pinned piece moves only along its pin (§21)
            n = chess.popcount(board.attacks_mask(sq) & ~board.occupied_co[color] & int(board.pin(color, sq)))
            label = f"{LETTER[board.piece_type_at(sq)]}{chess.square_name(sq)} {n}{' (pinned)' if pinned_ else ''}"
            reach.append((n, label))
        reach.sort(key=lambda x: -x[0])
        lines.append(f"{name} pieces' reach (squares each attacks or can enter, own pieces excluded): "
                     f"{', '.join(r for _, r in reach) or 'no pieces'}")  # fmt: skip
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        king = board.king(color)
        if color == board.turn:
            squares = sorted({m.to_square for m in board.legal_moves if m.from_square == king
                              and not board.is_castling(m)})  # fmt: skip
            how = "can move to (legal)"
        else:
            squares = [sq for sq in chess.scan_forward(board.attacks_mask(king) & ~board.occupied_co[color])
                       if not board.is_attacked_by(not color, sq)]  # fmt: skip
            how = "could step to (not attacked, not own-occupied)"
        lines.append(
            f"{name} king {chess.square_name(king)} {how}: {', '.join(chess.square_name(q) for q in squares) or 'nowhere'}"
        )
    if board.is_check():
        checkers = _short(board, board.checkers())
        lines.append(f"{'White' if board.turn else 'Black'} king is in check from {checkers}.")
    return "\n".join(lines)


def ref_label(ply: int, i: int) -> str:
    """A reference's label in the packet (§22): one position's games are told apart from its
    neighbours' in a batch, so a card cannot cite a game given to another position."""

    return f"P{ply}-R{i}"


def _castling(board: chess.Board, color: chess.Color, name: str, castled: dict) -> str:
    king = chess.square_name(board.king(color))
    if castled.get(name):
        side = "queenside" if castled[name].rstrip("+#").endswith("O-O-O") else "kingside"
        return f"{name} has castled {side} ({castled[name]}); its king is on {king}"
    home = chess.E1 if color == chess.WHITE else chess.E8
    rights = [s for s, has in (("kingside", board.has_kingside_castling_rights(color)),
                               ("queenside", board.has_queenside_castling_rights(color))) if has]  # fmt: skip
    if rights:
        return f"{name} has not castled; its king is on {king} and can still castle {' and '.join(rights)}"
    if board.king(color) == home:
        return f"{name} has not castled; its king is on {king} and can no longer castle"
    return f"{name} has not castled; its king has moved to {king} and can no longer castle"


def _material(board: chess.Board) -> str:
    """Who is ahead and by what, in words (§23: the points were in the packet and misread)."""

    points = {c: sum(VALUE[t] * len(board.pieces(t, c)) for t in VALUE) for c in chess.COLORS}
    extra = {chess.WHITE: [], chess.BLACK: []}
    for t in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
        d = len(board.pieces(t, chess.WHITE)) - len(board.pieces(t, chess.BLACK))
        if d:
            who = chess.WHITE if d > 0 else chess.BLACK
            extra[who].append(f"{abs(d)} {NAMES[t]}{'s' if abs(d) > 1 else ''}")
    diff = points[chess.WHITE] - points[chess.BLACK]
    head = ("Material is level" if diff == 0 else
            f"{'White' if diff > 0 else 'Black'} is ahead in material by {abs(diff)} point{'s' if abs(diff) > 1 else ''}")
    more = "; ".join(f"{'White' if c == chess.WHITE else 'Black'} has {' and '.join(extra[c])} more"
                     for c in chess.COLORS if extra[c])  # fmt: skip
    return f"{head} ({points[chess.WHITE]} against {points[chess.BLACK]})" + (f": {more}" if more else ": the same pieces")


def summary(pos: Position, board: chess.Board) -> str:
    """§23: the position's facts the writer misread most, as sentences it can repeat as they are."""

    facts = PawnsFamily().compute(SimpleNamespace(board=board))
    passed = {c: [p.square for p in facts.pawns if p.color == c and p.passed] for c in ("white", "black")}
    queens = [n for c, n in ((chess.WHITE, "White"), (chess.BLACK, "Black")) if board.pieces(chess.QUEEN, c)]
    lines = [
        "Summary (computed; state these as they are, and nothing about castling, material or passed pawns beyond them):",
        f"- {_castling(board, chess.WHITE, 'White', pos.castled)}.",
        f"- {_castling(board, chess.BLACK, 'Black', pos.castled)}.",
        f"- {_material(board)}.",
        f"- Passed pawns: White {', '.join(passed['white']) or 'none'}; Black {', '.join(passed['black']) or 'none'}.",
        f"- Queens on the board: {', '.join(queens) if queens else 'none'}.",
    ]
    return "\n".join(lines)


def position_text(pos: Position) -> str:
    board = chess.Board(pos.fen)
    parts = [
        f"## Position at ply {pos.ply}",
        f"Reached by {pos.san}. {'White' if board.turn else 'Black'} to move. FEN {pos.fen}",
        board_text(board),
        summary(pos, board),
        f"Engine (depth 12): evaluation {_eval_text(pos.evaluation)}",  # §16: its best move left out
        structure(board),
        relations(board),
    ]
    if pos.opening:
        o = pos.opening
        parts.append(f"Opening: {o['name']} ({o['eco']}), named up to ply {o['ply']}"
                     + ("; the game has just left the known lines" if o["in_book"] else "; the game left book earlier"))  # fmt: skip
    if pos.references:
        parts.append("References (similar positions in games of players rated 2000+):")
        parts += [reference_text(ref_label(pos.ply, i), board, ref) for i, ref in enumerate(pos.references, 1)]
    else:
        parts.append("References: none.")
    return "\n\n".join(parts)


def packet_moves(pos: Position) -> set[str]:
    """Every SAN move the packet names for this position (for the recorded facts, §4)."""

    moves = {pos.san.split(".")[-1].lstrip(".")}  # §16: the engine's best move is not in the packet
    for ref in pos.references:
        board = reference_board(ref)
        for uci in ref["moves"][ref["ply"] : ref["ply"] + SHOWN]:
            move = chess.Move.from_uci(uci)
            moves.add(board.san(move))
            board.push(move)
    return moves
