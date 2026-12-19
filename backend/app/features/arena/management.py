"""Persistent public content and manually maintained reservations, independent of the queue."""
from datetime import date, datetime, timezone
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.dialects.postgresql import JSONB, insert

from app.db.base import Base
from app.models.schemas import StoredText
from fastapi import HTTPException
from .registry import registry

profiles = sa.Table(
    "arena_model_profiles", Base.metadata,
    sa.Column("model_id", sa.String(100), primary_key=True),
    sa.Column("content", JSONB, nullable=False),
)
rules = sa.Table(
    "arena_rules", Base.metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("content", JSONB, nullable=False),
    sa.CheckConstraint("id = 1", name="ck_arena_rules_singleton"),
)
schedules = sa.Table(
    "arena_schedules", Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("white", sa.String(100), nullable=False),
    sa.Column("black", sa.String(100), nullable=False),
    sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("note", sa.Text, nullable=False),
    sa.CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="ck_arena_schedule_status"),
    sa.Index("ix_arena_schedules_time_id", "scheduled_at", "id"),
)

SECTION_IDS = ("gameplay", "time-control", "comparison", "records")
DEFAULT_RULES = {
    "title": "대국 규칙", "description": "모델 대국과 비교 실험의 진행 방식입니다.",
    "sections": [
        {"id": "gameplay", "title": "대국 진행", "paragraphs": [
            "양쪽 모델은 현재 FEN, 최근 8반수, 현재 국면의 등장 횟수와 순위 없는 전체 합법수를 받습니다. 시간제에서는 양측 잔여 시간도 제공합니다. 기본 표기는 UCI이며, 적응형 지시문과 SAN 표기를 선택할 수 있습니다. 양쪽과 색 교대 두 판에 같은 방식을 적용합니다.",
            "BAZE 또는 Anthropic 모델이 참가하거나 시각화 방식을 선택하면 양쪽 모두 착수와 함께 짧은 공개 해설과 예상 수순을 요청받습니다. 부가 정보가 없거나 잘못돼도 확인된 합법 수는 인정합니다. 출력 비용이 늘 수 있습니다.",
            "가능한 수가 하나뿐이면 모델 호출 없이 자동으로 둡니다. 형식 오류, 불법 수 또는 제공자의 출력 잘림은 시간과 호출 횟수가 남으면 같은 추론 설정으로 한 번만 다시 요청합니다. 두 번 모두 형식 오류 또는 불법 수이면 규칙패입니다. 출력 잘림 후 복구 실패나 제공자 장애는 승패 없이 중단합니다.",
            "체크메이트와 체스의 무승부 조건에 따라 대국을 마칩니다. 강제 메이트가 아니어도 모델이 승산이 희박하다고 판단하면 GG로 항복할 수 있습니다. 무승부 가능성이 있으면 계속 두도록 권합니다. 항복은 패배로 기록하며 한 수 실험에서는 허용하지 않습니다. 엔진은 항복을 결정하지 않습니다."]},
        {"id": "time-control", "title": "시계와 호출 한도", "paragraphs": [
            "시간제는 각 진영 30분, 추가 시간 없이 진행합니다. 제공자의 응답을 기다리는 시간만 해당 모델의 시계에서 차감하며 요청 전 대기는 제외합니다. 순수 기력은 경기 시계가 없으며 두 방식 모두 호출 횟수와 통신 무응답 규칙이 적용됩니다.",
            "토큰은 비용 비교를 위해 집계합니다. 진영별 입력 30,000개·출력 60,000개는 참고값이며, 초과해도 착수와 대국을 계속합니다. 추론은 출력에 포함됩니다. 사용량이 누락돼도 정상적인 착수는 인정하며, 해당 합계는 알 수 없음으로 표시합니다.",
            "추론 강도는 등록한 모델 설정을 따릅니다. Arena가 별도 토큰 한도를 두지 않으며 제공자의 자체 한도는 적용됩니다. 유료 모델은 참고값을 넘어 과금될 수 있습니다.",
            "시간 초과 시 상대의 체크메이트 가능 기물이 부족하면 무승부, 그렇지 않으면 시간패입니다. 호출 횟수 소진이나 제공자 장애는 승패 없는 종료 또는 중단입니다."]},
        {"id": "comparison", "title": "모델 비교", "paragraphs": [
            "같은 시작 위치에서 백과 흑을 바꾸어 두 판을 진행하거나, 각 모델이 같은 위치에서 한 수를 선택하도록 실험할 수 있습니다. 한 수 실험은 대국 결과와 합산하지 않습니다.",
            "단일 대국과 짝 대국은 Lichess 표본의 인기 오프닝 30개 중 하나와 그 뒤를 잇는 ECO 라인을 추첨합니다. 초기 배치부터 모델 호출과 시간 차감 없이 한 수씩 자동으로 두며, 짝 대국은 두 판에 같은 라인을 씁니다. 시작 위치를 직접 지정할 수도 있습니다.",
            "한 수 실험에서는 기존 지시문과 새 지시문, UCI·SAN 표기 방식을 같은 국면에서 비교할 수 있습니다. 실제 착수 시간에는 요청 전 대기와 재시도가 포함되며, 자동 착수는 모델 지표에서 제외합니다."]},
        {"id": "records", "title": "기록과 제공 범위", "paragraphs": [
            "기보와 제공되는 공개 추론 요약을 관전할 수 있습니다. 공개된 대국 일정은 운영자가 수동으로 등록하며 자동으로 실행되지 않습니다. 공식 Elo 및 리그 순위는 현재 제공하지 않습니다.",
            "분석 보드는 공개 요약에서 읽은 후보와 모델 응답의 예상 수순을 실제 착수·엔진 복기와 구별합니다. 수신 시각은 서버가 요약을 받은 시각이며 실제로 수를 생각한 시점은 아닙니다. 요약이 없다고 추론이 없었다는 뜻은 아닙니다.",
            "새 대국과 비교 실험은 모델 호출을 사용하며 요금이 발생할 수 있습니다. 실행 가능 여부는 서버 설정에 따릅니다."]},
    ],
}

ShortText = Annotated[StoredText, Field(min_length=1, max_length=200)]
Paragraph = Annotated[StoredText, Field(min_length=1, max_length=5000)]

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileInput(Input):
    display_name: ShortText
    company: ShortText
    description: StoredText = Field(max_length=5000)
    traits: list[ShortText] = Field(max_length=30)
    released: date | None

    @field_validator("released", mode="before")
    @classmethod
    def iso_date(cls, value):
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)):
            raise ValueError("출시일은 YYYY-MM-DD 형식이어야 합니다.")
        return value


class RuleSection(Input):
    id: Literal["gameplay", "time-control", "comparison", "records"]
    title: ShortText
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=30)


class RulesInput(Input):
    title: ShortText
    description: StoredText = Field(max_length=5000)
    sections: list[RuleSection] = Field(min_length=4, max_length=4)

    @field_validator("sections")
    @classmethod
    def fixed_sections(cls, value):
        if tuple(section.id for section in value) != SECTION_IDS:
            raise ValueError("규칙 섹션 순서와 ID를 변경할 수 없습니다.")
        return value


class ScheduleInput(Input):
    white: StoredText = Field(min_length=1, max_length=100)
    black: StoredText = Field(min_length=1, max_length=100)
    scheduled_at: datetime
    status: Literal["draft", "published", "cancelled"]
    note: StoredText = Field(max_length=5000)

    @field_validator("scheduled_at", mode="before")
    @classmethod
    def iso_datetime(cls, value):
        if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T", value):
            raise ValueError("일시는 시간대가 포함된 ISO 형식이어야 합니다.")
        return value

    @field_validator("scheduled_at")
    @classmethod
    def utc_time(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("시간대가 필요합니다.")
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as exc:
            raise ValueError("UTC 기준으로 유효한 일시를 선택하세요.") from exc


async def get_profiles(conn):
    rows = await conn.execute(sa.select(profiles))
    return {row.model_id: row.content for row in rows}


async def put_profile(conn, model_id: str, value: ProfileInput):
    statement = insert(profiles).values(model_id=model_id, content=value.model_dump(mode="json"))
    await conn.execute(statement.on_conflict_do_update(index_elements=[profiles.c.model_id], set_={"content": statement.excluded.content}))


async def get_rules(conn):
    return await conn.scalar(sa.select(rules.c.content).where(rules.c.id == 1)) or DEFAULT_RULES


async def put_rules(conn, value: RulesInput):
    statement = insert(rules).values(id=1, content=value.model_dump(mode="json"))
    await conn.execute(statement.on_conflict_do_update(index_elements=[rules.c.id], set_={"content": statement.excluded.content}))


async def list_schedules(conn, limit: int, offset: int, *, include_drafts: bool):
    query = sa.select(schedules)
    if not include_drafts:
        query = query.where(schedules.c.status != "draft")
    rows = (await conn.execute(query.order_by(schedules.c.scheduled_at.desc(), schedules.c.id.desc()).limit(limit + 1).offset(offset))).mappings().all()
    return {"schedules": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}


async def validate_schedule_models(conn, value: ScheduleInput):
    ids = {value.white, value.black}
    found = set((await conn.execute(sa.select(registry.c.id).where(registry.c.id.in_(ids)))).scalars())
    if ids != found:
        raise HTTPException(422, "등록되지 않은 모델입니다.")


async def create_schedule(conn, value: ScheduleInput):
    await validate_schedule_models(conn, value)
    row = {"id": uuid4(), **value.model_dump()}
    await conn.execute(schedules.insert().values(**row))
    return row


async def update_schedule(conn, key: UUID, value: ScheduleInput):
    await validate_schedule_models(conn, value)
    result = await conn.execute(schedules.update().where(schedules.c.id == key).values(**value.model_dump()).returning(schedules))
    row = result.mappings().first()
    return dict(row) if row else None
