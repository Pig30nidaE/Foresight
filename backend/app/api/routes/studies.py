"""Owner-only Lab studies. No public lookup, forum side effects or engine searches."""
import asyncio
import re
from datetime import datetime
from io import StringIO
from typing import Annotated
from uuid import UUID

import chess.pgn
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.api.deps import TEXT_PATTERN, PageNumber, get_current_user_completed
from app.core.limiter import limiter
from app.db.models.forum import User
from app.db.models.study import Study
from app.db.session import get_async_session
from app.ml.game_analyzer import MAX_GAME_PLIES, MAX_PGN_LENGTH
from app.ml.position_analysis import position_board
from app.shared.services.opening_db import opening_label

router = APIRouter(prefix="/studies")
Owner = Annotated[User, Depends(get_current_user_completed)]
Session = Annotated[AsyncSession, Depends(get_async_session)]


class StudyTitle(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$")]


class StudyInput(StudyTitle):
    pgn: str = Field(min_length=1, max_length=MAX_PGN_LENGTH, pattern=r"^[^\x00]+$")
    path: list[Annotated[int, Field(strict=True, ge=0)]] = Field(max_length=MAX_GAME_PLIES)


class StudySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    fen: str
    ply: int
    opening: str | None
    variation_count: int
    annotation_count: int
    created_at: datetime
    updated_at: datetime


class StudyDetail(StudySummary):
    pgn: str
    path: list[int]


class StudyList(BaseModel):
    items: list[StudySummary]
    total: int


class _StudyReader(chess.pgn.GameBuilder):
    """Bound traversal before constructing arbitrary amounts of history or nested boards."""
    moves = 0

    def handle_error(self, error: Exception) -> None:
        raise ValueError("Invalid study PGN") from error

    def end_headers(self) -> None:
        if self.game.headers.get("Variant", "standard").lower() not in {"standard", "chess", "normal"}:
            raise ValueError("Unsupported variant")
        if fen := self.game.headers.get("FEN"):
            if len(fen) > 120:
                raise ValueError("Invalid FEN")
            position_board(fen)

    def visit_move(self, board: chess.Board, move: chess.Move) -> None:
        self.moves += 1
        if not move or self.moves > 2000 or len(board.move_stack) >= MAX_GAME_PLIES:
            raise ValueError("Invalid or oversized move list")
        super().visit_move(board, move)

    def begin_variation(self) -> None:
        if len(self.variation_stack) > 32 or self.variation_stack[-1].parent is None:
            raise ValueError("Invalid variation")
        super().begin_variation()


def _study_values(payload: StudyInput) -> dict:
    try:
        stream = StringIO(payload.pgn)
        game = chess.pgn.read_game(stream, Visitor=_StudyReader)
        if game is None or stream.read().strip() or (
            not game.variations and not re.search(r"(?:^|\s)(?:1-0|0-1|1/2-1/2|\*)\s*$", payload.pgn)
        ):
            raise ValueError("Expected a single game")
        board = game.board()
        if not board.is_valid() or board.chess960:
            raise ValueError("Invalid position")
        current = game
        opening = opening_label(board.fen())
        for index in payload.path:
            current = current.variations[index]
            board.push(current.move)
            opening = opening_label(board.fen()) or opening
    except (IndexError, ValueError) as exc:
        raise HTTPException(422, "Invalid PGN or selected variation") from exc

    pending = [game]
    variations = annotations = 0
    while pending:
        node = pending.pop()
        variations += max(0, len(node.variations) - 1)
        annotations += bool(node.comment) + bool(node.starting_comment) + len(node.nags)
        pending.extend(node.variations)
    return dict(title=payload.title, path=payload.path, pgn=payload.pgn, fen=board.fen(),
                opening=opening["name"] if opening else None,
                variation_count=variations, annotation_count=annotations)


@router.get("", response_model=StudyList)
@limiter.limit("60/minute")
async def list_studies(request: Request, me: Owner, db: Session, page: PageNumber = 1,
                       page_size: int = Query(12, ge=1, le=50), q: str = Query("", max_length=200, pattern=TEXT_PATTERN)):
    filters = [Study.user_id == me.id]
    if query := q.strip():
        filters.append(Study.title.icontains(query, autoescape=True) | Study.opening.icontains(query, autoescape=True))
    stmt = (select(Study, func.count().over()).options(defer(Study.pgn)).where(*filters)
            .order_by(Study.updated_at.desc(), Study.id.desc()).offset((page - 1) * page_size).limit(page_size))
    rows = (await db.execute(stmt)).all()
    total = rows[0][1] if rows else 0
    if not rows and page > 1:
        total = await db.scalar(select(func.count()).select_from(Study).where(*filters))
    return {"items": [record for record, _ in rows], "total": total}


@router.get("/{study_id}", response_model=StudyDetail)
@limiter.limit("60/minute")
async def get_study(request: Request, study_id: UUID, me: Owner, db: Session):
    record = await db.scalar(select(Study).where(Study.user_id == me.id, Study.id == study_id))
    if record is None:
        raise HTTPException(404, "Study not found")
    return record


@router.post("", response_model=StudySummary, status_code=201)
@limiter.limit("20/minute")
async def create_study(request: Request, payload: StudyInput, me: Owner, db: Session):
    record = Study(user_id=me.id, **await asyncio.to_thread(_study_values, payload))
    db.add(record)
    await db.commit()
    return record


@router.put("/{study_id}", response_model=StudySummary)
@limiter.limit("20/minute")
async def update_study(
    request: Request, study_id: UUID, payload: StudyInput, me: Owner, db: Session, updated_at: datetime | None = None,
):
    return await _update(db, me, study_id, await asyncio.to_thread(_study_values, payload), updated_at)


@router.patch("/{study_id}", response_model=StudySummary)
@limiter.limit("20/minute")
async def rename_study(
    request: Request, study_id: UUID, payload: StudyTitle, me: Owner, db: Session, updated_at: datetime | None = None,
):
    return await _update(db, me, study_id, {"title": payload.title}, updated_at)


async def _write(db: AsyncSession, me: User, study_id: UUID, expected: datetime | None, statement):
    owner = (Study.user_id == me.id, Study.id == study_id)
    if expected is not None:
        statement = statement.where(Study.updated_at == expected)
    record = await db.scalar(statement.where(*owner))
    if record is None:
        if expected is not None and await db.scalar(select(Study.id).where(*owner)):
            raise HTTPException(409, "Study has changed. Open the latest version.")
        raise HTTPException(404, "Study not found")
    return record


async def _update(db: AsyncSession, me: User, study_id: UUID, values: dict, expected: datetime | None) -> Study:
    record = await _write(db, me, study_id, expected, update(Study).values(**values).returning(Study))
    await db.commit()
    return record


@router.delete("/{study_id}", status_code=204)
@limiter.limit("60/minute")
async def delete_study(request: Request, study_id: UUID, me: Owner, db: Session, updated_at: datetime | None = None):
    await _write(db, me, study_id, updated_at, delete(Study).returning(Study.id))
    await db.commit()
    return Response(status_code=204)
