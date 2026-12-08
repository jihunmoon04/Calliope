"""PX-D §3.3, filter 1: a reference game is dropped when its side blunders in what is shown."""

from __future__ import annotations

import chess
import chess.engine

from tools.positional.index import reference_board
from tools.positional.packet import SHOWN  # judged: exactly the plies the packet shows

LIMIT = 200  # a move losing this much (centipawns) is a blunder
CLIP = 1000  # evaluations are clipped first: a won game staying won is not a blunder
DEPTH = 12


def _score(engine: chess.engine.SimpleEngine, board: chess.Board, depth: int) -> int:
    """The side to move's evaluation, clipped."""

    if board.is_checkmate():
        return -CLIP
    if board.is_game_over():
        return 0
    # a new game each time (`ucinewgame`): the hash of earlier searches would make a loss near the
    # limit depend on what was searched before (P3)
    info = engine.analyse(board, chess.engine.Limit(depth=depth), game=object())
    return max(-CLIP, min(CLIP, info["score"].pov(board.turn).score(mate_score=10_000)))


def blunder(engine: chess.engine.SimpleEngine, ref: dict, *, plies: int = SHOWN, depth: int = DEPTH,
            limit: int = LIMIT) -> dict | None:  # fmt: skip
    """The reference side's first move in the shown plies that loses `limit` or more, else None."""

    board = reference_board(ref)
    line = ref["moves"][ref["ply"] : ref["ply"] + plies]
    boards = [board.copy()]  # with the game's moves, so a repetition draw is seen (PX-D §21)
    for uci in line:
        board.push_uci(uci)
        boards.append(board.copy())
    scores: dict[int, int] = {}

    def score(i: int) -> int:  # evaluated when needed, so the search stops at the first blunder
        if i not in scores:
            scores[i] = _score(engine, boards[i], depth)
        return scores[i]

    for i in range(0, len(line), 2):  # the reference side's own moves
        loss = score(i) + score(i + 1)  # before, minus the opponent's view after
        if loss >= limit:
            return {"at": i, "move": boards[i].san(chess.Move.from_uci(line[i])), "loss": loss}
    return None
