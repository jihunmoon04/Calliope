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


def _counts(board: chess.Board) -> str:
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
    lines.append(f"Material: {_counts(board)}")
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
    """§25: the position in the large (`large`) and its references' flows (`reference_large`).
    The relations (§16), the summary (§23) and the references' ply-by-ply detail (§17) are kept
    as functions but no longer sent."""

    board = chess.Board(pos.fen)
    parts = [
        f"## Position at ply {pos.ply}",
        f"Reached by {pos.san}. {'White' if board.turn else 'Black'} to move. FEN {pos.fen}",
        board_text(board),
        large(pos, board),
    ]
    if pos.opening:
        o = pos.opening
        parts.append(f"Opening: {o['name']} ({o['eco']}), named up to ply {o['ply']}"
                     + ("; the game has just left the known lines" if o["in_book"] else "; the game left book earlier"))  # fmt: skip
    if pos.references:
        parts.append("References (similar positions in games of players rated 2000+):")
        parts += [reference_large(ref_label(pos.ply, i), board, ref) for i, ref in enumerate(pos.references, 1)]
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


# §25 (guide v10): the position and the references in the large. The owner (2026-12-07): the card
# is for the long-term strategy and the flow seen in similar games, not for which piece attacks
# which; the square-by-square relations (§16), the recent plies and the reference's ply-by-ply
# detail drew the cards into the move commentary's kind of sentence, and are left out.
KO = {chess.PAWN: "폰", chess.KNIGHT: "나이트", chess.BISHOP: "비숍", chess.ROOK: "룩", chess.QUEEN: "퀸",
      chess.KING: "킹"}  # fmt: skip
KO_SIDE = {chess.WHITE: "백", chess.BLACK: "흑"}
WINGS = (("q", "퀸사이드", "a–c파일", (0, 1, 2)), ("c", "중앙", "d–e파일", (3, 4)), ("k", "킹사이드", "f–h파일", (5, 6, 7)))
KO_WING = {key: name for key, name, _, _ in WINGS}
ORDER = (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)
FLAGS = (("isolated", "고립 폰"), ("doubled", "이중 폰"), ("backward", "후진 폰"), ("passed", "통과 폰"))


def _wing(square: int) -> str:
    f = chess.square_file(square)
    return next(key for key, _, _, files in WINGS if f in files)


def _king_ko(board: chess.Board, color: chess.Color, castled: dict) -> str:
    side, name = KO_SIDE[color], "White" if color == chess.WHITE else "Black"
    king = board.king(color)
    if castled.get(name):
        wing = "퀸사이드" if castled[name].rstrip("+#").endswith("O-O-O") else "킹사이드"
        return f"{side}은 {wing}로 캐슬링했다."
    home = chess.E1 if color == chess.WHITE else chess.E8
    if king == home:
        can = board.has_castling_rights(color)
        return f"{side}은 아직 캐슬링하지 않아 킹이 중앙에 있다" + (" (캐슬링할 수 있다)." if can else " (더는 캐슬링할 수 없다).")
    return f"{side}은 캐슬링하지 않았고, 킹은 {KO_WING[_wing(king)]}에 있다."


def _ahead(diff: int, unit: str) -> str:
    return f"{KO_SIDE[chess.WHITE if diff > 0 else chess.BLACK]}이 {abs(diff)}{unit} 앞선다"


def _material_ko(board: chess.Board) -> str:
    """§29: the points with the pawns, the pieces without them and the pawns, each said apart (v13's
    「기물은 흑이 2점 앞선다」 counted the pawns and was read as the pieces)."""

    def points(c: chess.Color, types) -> int:
        return sum(VALUE[t] * len(board.pieces(t, c)) for t in types)

    pieces = [t for t in ORDER if t != chess.PAWN]
    extra = {chess.WHITE: [], chess.BLACK: []}
    for t in pieces:
        d = len(board.pieces(t, chess.WHITE)) - len(board.pieces(t, chess.BLACK))
        if d:
            extra[chess.WHITE if d > 0 else chess.BLACK].append(f"{KO[t]} {abs(d)}개")
    total = points(chess.WHITE, VALUE) - points(chess.BLACK, VALUE)
    piece = points(chess.WHITE, pieces) - points(chess.BLACK, pieces)
    pawn = len(board.pieces(chess.PAWN, chess.WHITE)) - len(board.pieces(chess.PAWN, chess.BLACK))
    out = ["기물 점수(폰 포함)는 " + ("균형이다." if total == 0 else _ahead(total, "점") + ".")]
    which = [f"{KO_SIDE[c]}은 {'와 '.join(extra[c])}" for c in chess.COLORS if extra[c]]
    kinds = f"({', '.join(which)}가 더 많다)" if which else "(구성도 같다)"
    out.append(("폰을 뺀 기물 점수는 같다" if piece == 0 else f"폰을 뺀 기물 점수는 {_ahead(piece, '점')}") + kinds + ".")
    out.append("폰 수는 같다." if pawn == 0 else f"폰은 {KO_SIDE[chess.WHITE if pawn > 0 else chess.BLACK]}이 {abs(pawn)}개 더 많다.")
    return " ".join(out)


def _phase_ko(board: chess.Board, ply: int) -> str:
    pieces = chess.popcount(board.occupied) - chess.popcount(board.pawns) - 2
    if pieces <= 6 or (not board.queens and pieces <= 8):
        return "엔드게임"
    return "오프닝에서 미들게임으로 넘어가는 단계" if ply <= 24 else "미들게임"


def _eval_ko(ev: dict | None) -> str:
    if not ev:
        return "알 수 없다"
    cp = ev.get("cp", 0)
    side = KO_SIDE[chess.WHITE if cp > 0 else chess.BLACK]
    if abs(cp) < 50:
        return "형세는 비슷하다"
    if abs(cp) < 150:
        return f"{side}이 조금 낫다"
    return f"{side}이 낫다" if abs(cp) < 300 else f"{side}이 크게 앞선다"


def _symmetry_ko(board: chess.Board) -> str:
    """§28: whether the pawns stand on the same files in the same numbers (v12 read "equal pawns on
    every wing" as a symmetric structure), and if not, which files differ."""

    per = {c: [sum(1 for sq in board.pieces(chess.PAWN, c) if chess.square_file(sq) == f) for f in range(8)]
           for c in chess.COLORS}  # fmt: skip
    if per[chess.WHITE] == per[chess.BLACK]:
        return "양쪽 폰이 같은 파일에 같은 수로 있다(대칭 구조)."
    only = {c: [chess.FILE_NAMES[f] for f in range(8) if per[c][f] and not per[not c][f]] for c in chess.COLORS}
    parts = [f"{KO_SIDE[c]}에만 폰이 있는 파일: {', '.join(only[c])}" for c in chess.COLORS if only[c]]
    head = "양쪽 폰의 파일 배치가 달라 대칭 구조가 아니다"
    return head + (f" ({'; '.join(parts)})." if parts else " (같은 파일에 놓인 폰의 수가 다르다).")


def large(pos: Position, board: chess.Board) -> str:
    """The position in the large, in Korean: the phase, the kings, the material, the engine in words,
    the pawns by wing and the structure's features by file."""

    facts = PawnsFamily().compute(SimpleNamespace(board=board))
    lines = ["국면의 큰 틀 (코드가 계산한 것):",
             f"- 단계: {_phase_ko(board, pos.ply)}.",
             f"- 킹: {_king_ko(board, chess.WHITE, pos.castled)} {_king_ko(board, chess.BLACK, pos.castled)}"]  # fmt: skip
    wings = {c: _wing(board.king(c)) for c in chess.COLORS}
    if "c" not in wings.values() and wings[chess.WHITE] != wings[chess.BLACK]:
        lines.append("- 양쪽 킹이 서로 반대쪽 날개에 있다.")
    lines += [f"- 기물과 폰: {_material_ko(board)}",f"- 엔진(깊이 12)으로 본 형세: {_eval_ko(pos.evaluation)}."]
    lines.append("폰 구조:")
    counts, more = [], {chess.WHITE: [], chess.BLACK: []}
    for key, name, files_ko, files in WINGS:
        n = {c: sum(1 for sq in board.pieces(chess.PAWN, c) if chess.square_file(sq) in files) for c in chess.COLORS}
        counts.append(f"{name}({files_ko}) 백 {n[chess.WHITE]}·흑 {n[chess.BLACK]}")
        if n[chess.WHITE] != n[chess.BLACK]:
            who = chess.WHITE if n[chess.WHITE] > n[chess.BLACK] else chess.BLACK
            more[who].append(f"{name}에 {abs(n[chess.WHITE] - n[chess.BLACK])}개")
    lines.append(f"- 날개별 폰: {', '.join(counts)}.")
    said = [f"{KO_SIDE[c]}은 {', '.join(more[c])}" for c in chess.COLORS if more[c]]
    if said:
        lines.append(f"- 폰이 더 많은 날개: {'; '.join(said)}.")
    lines.append(f"- 폰 배치: {_symmetry_ko(board)}")
    for color, key in ((chess.WHITE, "white"), (chess.BLACK, "black")):
        own = [p for p in facts.pawns if p.color == key]
        feats = []
        for flag, ko in FLAGS:
            files = sorted({p.square[0] for p in own if getattr(p, flag)})
            if files:
                feats.append(f"{ko} {', '.join(f + '파일' for f in files)}")
        lines.append(f"- {KO_SIDE[color]}의 폰: {'; '.join(feats) if feats else '고립·이중·후진·통과 폰 없음'}.")
    open_, half = [], {chess.WHITE: [], chess.BLACK: []}
    for f in facts.files:
        if f.white_pawns == 0 and f.black_pawns == 0:
            open_.append(f.file)
        elif f.white_pawns == 0:
            half[chess.WHITE].append(f.file)
        elif f.black_pawns == 0:
            half[chess.BLACK].append(f.file)
    lines.append(f"- 열린 파일: {', '.join(open_) or '없음'}. 반열린 파일: 백 쪽 {', '.join(half[chess.WHITE]) or '없음'}, "
                 f"흑 쪽 {', '.join(half[chess.BLACK]) or '없음'}.")  # fmt: skip
    locked = sorted({chess.FILE_NAMES[chess.square_file(sq)] for sq in board.pieces(chess.PAWN, chess.WHITE)
                     if chess.square_rank(sq) < 7 and board.piece_at(sq + 8) == chess.Piece(chess.PAWN, chess.BLACK)})  # fmt: skip
    lines.append(f"- 서로 막힌 폰: {', '.join(f + '파일' for f in locked)}." if locked else "- 서로 막힌 폰: 없음.")
    return "\n".join(lines)


def plan_ko(board: chess.Board, ucis: list[str]) -> str:
    """§25: what a reference's shown plies did, by side: where its moves went, each piece's route,
    the pawn advances (a break when it takes a pawn or meets one), the captures, castling, checks
    and the material before and after. Computed, so the writer can tell a flow without summing
    moves itself (§23's "a series of checks")."""

    b = board.copy(stack=False)
    ident = {sq: sq for sq in chess.scan_forward(b.occupied)}  # a piece known by its first square
    # §29: a side's routes and castling in the order each first moved (v13 listed castling last and
    # the writer told it as the last thing done)
    routes: dict = {}
    pawns = {chess.WHITE: [], chess.BLACK: []}
    took = {chess.WHITE: [], chess.BLACK: []}
    wing_count = {chess.WHITE: {}, chess.BLACK: {}}
    checks = {chess.WHITE: 0, chess.BLACK: 0}
    start = {c: sum(VALUE[t] * len(b.pieces(t, c)) for t in VALUE) for c in chess.COLORS}
    for uci in ucis:
        move = chess.Move.from_uci(uci)
        piece = b.piece_at(move.from_square)
        color = piece.color
        san = numbered(b, b.san(move))
        wing_count[color][_wing(move.to_square)] = wing_count[color].get(_wing(move.to_square), 0) + 1
        if b.gives_check(move):
            checks[color] += 1
        taken = b.piece_at(move.to_square)
        if b.is_en_passant(move):
            taken = chess.Piece(chess.PAWN, not color)
        if taken and not b.is_castling(move):
            # §29: where and with what (v13's bare list was retold with the wrong captor)
            took[color].append(f"{chess.square_name(move.to_square)}의 {KO[taken.piece_type]}({_ro(KO[piece.piece_type])})")
            ident.pop(move.to_square, None)
        if b.is_castling(move):
            wing = "킹사이드" if chess.square_file(move.to_square) > 4 else "퀸사이드"
            routes[("castle", color)] = [color, None, [f"{wing} 캐슬링"]]
            rank = chess.square_rank(move.from_square)
            rook_from, rook_to = (chess.square(7, rank), chess.square(5, rank)) if wing == "킹사이드" else \
                (chess.square(0, rank), chess.square(3, rank))  # fmt: skip
            ident[rook_to] = ident.pop(rook_from, rook_from)
        elif piece.piece_type == chess.PAWN:
            after = b.copy(stack=False)
            after.push(move)
            meets = bool(after.attacks(move.to_square) & after.pieces(chess.PAWN, not color))
            broke = (taken is not None and taken.piece_type == chess.PAWN) or meets
            pawns[color].append((f"{san}({KO_WING[_wing(move.to_square)]}{', 폰 브레이크' if broke else ''})", broke))
        else:
            pid = ident.get(move.from_square, move.from_square)
            r = routes.setdefault(pid, [color, piece.piece_type, [chess.square_name(move.from_square)]])
            r[2].append(chess.square_name(move.to_square) + _along(piece.piece_type, move))
        ident[move.to_square] = ident.pop(move.from_square, move.from_square)
        b.push(move)
    end = {c: sum(VALUE[t] * len(b.pieces(t, c)) for t in VALUE) for c in chess.COLORS}
    lines = [f"그 대국에서 이어진 {len(ucis)}수의 흐름 (코드가 계산한 것):"]
    for color in chess.COLORS:
        side, n = KO_SIDE[color], sum(wing_count[color].values())
        if not n:
            continue
        where = ", ".join(f"{KO_WING[k]} {wing_count[color][k]}" for k in ("q", "c", "k") if wing_count[color].get(k))
        lines.append(f"- {side}의 수 {n}개가 닿은 곳: {where}.")
        moved = [sq[0] if t is None else f"{KO[t]} {'→'.join(sq)}" for c, t, sq in routes.values() if c == color]
        if moved:
            lines.append(f"- {side} 기물의 이동(처음 움직인 차례대로): {'; '.join(moved)}.")
        if pawns[color]:
            plain = sum(1 for _, broke in pawns[color] if not broke)
            note = "" if not plain else (" 모두 상대 폰과 닿지 않은 전진이다(폰 브레이크가 아니다)." if plain == len(pawns[color])
                                         else " 표시 없는 전진은 상대 폰과 닿지 않았다(폰 브레이크가 아니다).")  # fmt: skip
            lines.append(f"- {side} 폰의 전진: {', '.join(s for s, _ in pawns[color])}.{note}")
        if took[color]:
            lines.append(f"- {side}이 잡은 것: {', '.join(took[color])}.")
        if checks[color]:
            lines.append(f"- {side}의 체크: {checks[color]}번.")

    def balance(p: dict) -> str:
        d = p[chess.WHITE] - p[chess.BLACK]
        return "균형" if d == 0 else f"{KO_SIDE[chess.WHITE if d > 0 else chess.BLACK]} {abs(d)}점 앞섬"

    lines.append(f"- 기물 점수(폰 포함): {balance(start)} → {balance(end)}.")
    return "\n".join(lines)


def _ro(word: str) -> str:
    """The instrumental particle: 으로 after a final consonant other than ㄹ, else 로."""

    final = (ord(word[-1]) - 0xAC00) % 28
    return word + ("으로" if final and final != 8 else "로")


def _along(piece_type: int, move: chess.Move) -> str:
    """§29: a rook's or queen's straight step said as a file or a rank (v13: 「2파일」 for a2→e2 and
    「d파일로 돌렸다」 for d8→d5)."""

    if piece_type not in (chess.ROOK, chess.QUEEN):
        return ""
    a, b = move.from_square, move.to_square
    if chess.square_file(a) == chess.square_file(b):
        return f"({chess.FILE_NAMES[chess.square_file(a)]}파일 안에서)"
    if chess.square_rank(a) == chess.square_rank(b):
        return f"({chess.square_rank(a) + 1}랭크 안에서)"
    return ""


def reference_large(label: str, query: chess.Board, ref: dict) -> str:
    """§25: a reference for the large view: who, where, how it differs, the shown moves as a line
    and their flow, and how the game ended or that it went on."""

    h = ref["headers"]
    board = reference_board(ref)
    shown = ref["moves"][ref["ply"] : ref["ply"] + SHOWN]
    more = len(ref["moves"]) > ref["ply"] + len(shown)
    return "\n".join([
        f"### {label}: {_who(h, 'White')} – {_who(h, 'Black')}",
        f"Event: {h.get('Event', '?')}, {_year(h)}. Result: {h.get('Result', '?')}. Distance: {ref['distance']}",
        "Differences from the position (here = the user's game, there = this game), for judging the fit only:",
        differences(query, board),
        f"Its moves from the similar position: {line_san(board, shown)}",
        plan_ko(board, shown),
        ("The game went on after these moves; nothing after them is shown." if more
         else f"The game ended here ({h.get('Result', '?')})."),
        f"Link: {h.get('GameURL') or h.get('Site', '')}",
    ])  # fmt: skip
