"""Collect review iterations without a synchronous queue round trip per UCI line."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterator, Sequence
from typing import cast

import chess
import chess.engine


logger = logging.getLogger(__name__)


class _DeferredPV(Sequence[chess.Move]):
    """Validate the root immediately; decode the legal continuation on demand."""

    __slots__ = ("_board", "_first", "_tail", "_moves")

    def __init__(self, board: chess.Board, tokens: list[str], end: int) -> None:
        self._board: chess.Board | None = board.copy(stack=False)
        self._first = self._board.parse_uci(tokens[0])
        self._tail: list[str] | None = tokens[1:end]
        self._moves: list[chess.Move] | None = None

    def __bool__(self) -> bool:
        return True

    def _decode(self) -> list[chess.Move]:
        if self._moves is None:
            moves = [self._first]
            board = self._board
            assert board is not None and self._tail is not None
            board.push(self._first)
            for token in self._tail:
                try:
                    moves.append(board.push_uci(token))
                except ValueError:
                    # Match the UCI parser: retain the legal prefix, never an
                    # invalid continuation. Published PVs are checked again.
                    logger.warning("Invalid UCI variation move %r at %s", token, board.fen())
                    break
            self._moves = moves
            self._board = None
            self._tail = None
        return self._moves

    def __getitem__(self, index):
        return self._first if index == 0 else self._decode()[index]

    def __len__(self) -> int:
        return len(self._decode())

    def __iter__(self) -> Iterator[chess.Move]:
        return iter(self._decode())


def _parse_review_info(arg: str, board: chess.Board) -> chess.engine.InfoDict:
    """Reuse the pinned python-chess 1.2 parser for scores and scalar fields."""
    if board.chess960 or type(board).uci_variant != "chess" or arg.startswith("string "):
        return chess.engine._parse_uci_info(arg, board)
    head, separator, tail = arg.partition(" pv ")
    if not separator:
        return chess.engine._parse_uci_info(arg, board)
    tokens = tail.split(" ")
    end = 0
    while end < len(tokens) and chess.engine.UCI_REGEX.match(tokens[end]):
        end += 1
    if not end:
        return chess.engine._parse_uci_info(arg, board)
    if end < len(tokens):
        head += " " + " ".join(tokens[end:])
    info = chess.engine._parse_uci_info(head, board)
    try:
        # The review collector uses PV as a sequence, not a mutable list.
        info["pv"] = _DeferredPV(board, tokens, end)  # type: ignore[typeddict-item]
    except ValueError:
        return chess.engine._parse_uci_info(arg, board)
    return info


class _ReviewProtocol(chess.engine.UciProtocol):
    def __init__(self) -> None:
        super().__init__()
        self._review_handler: Callable[[str], None] | None = None

    def line_received(self, line: str) -> None:
        # This is python-chess's public notification hook; the ordinary UCI
        # command still owns configuration, history, bestmove and termination.
        if self._review_handler is not None and line.startswith("info "):
            self._review_handler(line[5:])

    async def collect_pv_infos(
        self, board: chess.Board, limit: chess.engine.Limit, *, multipv: int,
        game: object | None, root_moves: list[chess.Move] | None,
        on_info: Callable[[chess.engine.InfoDict], bool], timeout: float | None,
    ) -> None:
        if self._review_handler is not None:
            raise chess.engine.EngineError("Review engine already collecting a search")
        stopped = False
        failure: Exception | None = None

        def receive(arg: str) -> None:
            nonlocal stopped, failure
            if stopped or " pv " not in arg:
                return
            try:
                should_stop = on_info(_parse_review_info(arg, board))
            except Exception as exc:
                failure = exc
                should_stop = True
            if should_stop:
                stopped = True
                # Stop immediately on the engine loop, even if the coroutine
                # returning AnalysisResult has not yet resumed. The normal
                # command handles bestmove and acknowledges completion below.
                self.send_line("stop")

        self._review_handler = receive
        try:
            analysis = await asyncio.wait_for(
                self.analysis(board, limit, multipv=multipv, game=game,
                              root_moves=root_moves, info=chess.engine.INFO_NONE), timeout,
            )
            # INFO_NONE keeps the normal command's queue empty. We collect
            # scores through the hook and always wait for the command to finish.
            with analysis:
                await analysis.wait()
            if failure is not None:
                raise failure
        finally:
            self._review_handler = None


class ReviewEngine(chess.engine.SimpleEngine):
    """A normal UCI engine with a lower-overhead path for review PV iterations."""

    @classmethod
    def popen_uci(cls, command: str | list[str], **popen_args) -> ReviewEngine:
        return cast(ReviewEngine, cls.popen(_ReviewProtocol, command, **popen_args))

    def collect_pv_infos(
        self, board: chess.Board, limit: chess.engine.Limit, *, multipv: int,
        game: object | None, root_moves: list[chess.Move] | None,
        on_info: Callable[[chess.engine.InfoDict], bool],
    ) -> None:
        # Use the same shutdown guard and event loop as SimpleEngine.analysis,
        # but submit exactly one coroutine for the whole independent query.
        protocol = cast(_ReviewProtocol, self.protocol)
        with self._not_shut_down():
            future = asyncio.run_coroutine_threadsafe(
                protocol.collect_pv_infos(board, limit, multipv=multipv, game=game,
                                          root_moves=root_moves, on_info=on_info,
                                          timeout=self.timeout),
                protocol.loop,
            )
        future.result()
