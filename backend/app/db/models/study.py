from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Study(Base):
    __tablename__ = "lab_studies"
    __table_args__ = (Index("ix_lab_studies_user_updated", "user_id", "updated_at", "id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    pgn: Mapped[str] = mapped_column(Text)
    # Child indexes through the PGN tree locate the selected move even in a nested RAV.
    path: Mapped[list[int]] = mapped_column(JSONB)
    fen: Mapped[str] = mapped_column(String(120))
    opening: Mapped[str | None] = mapped_column(String(300))
    variation_count: Mapped[int]
    annotation_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @property
    def ply(self) -> int:
        return len(self.path)
