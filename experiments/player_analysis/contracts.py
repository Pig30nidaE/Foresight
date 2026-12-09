"""Versioned, service-independent records for the offline player-analysis pilot."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Iterator

SCHEMA_VERSION = "player-analysis-v1"
PARSER_VERSION = "pgn-clock-v1"
DETECTOR_VERSION = "situations-pilot-v1"


@dataclass(frozen=True)
class GameRevision:
    platform: str
    source_game_id: str
    revision_id: str
    pgn_sha256: str
    initial_fen: str
    started_at: str | None
    ended_at: str | None
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    time_control: str
    base_seconds: float | None
    increment_seconds: float | None
    clock_rule: str
    result: str
    termination: str | None
    variant: str
    source: str
    moves: tuple[str, ...]
    status: str
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class DecisionRecord:
    revision_id: str
    ply: int
    actor: str
    color: str
    before_fen: str
    actual_uci: str
    clock_before: float | None
    clock_after: float | None
    elapsed_seconds: float | None
    clock_status: str
    clock_source: str
    parser_version: str = PARSER_VERSION


@dataclass(frozen=True)
class Assessment:
    revision_id: str
    ply: int
    actor: str
    policy_id: str
    status: str
    best: dict[str, Any] | None = None
    actual: dict[str, Any] | None = None
    expected_score_loss: float | None = None
    cp_loss: float | None = None
    mistake: bool | None = None
    selection_probability: float = 1.0
    issues: tuple[str, ...] = ()
    cache_key: str | None = None


@dataclass(frozen=True)
class SituationObservation:
    revision_id: str
    ply: int
    actor: str
    situation: str
    role: str
    stage: str
    kind: str
    truth: bool | None
    related_plies: tuple[int, ...] = ()
    evidence: dict[str, Any] = field(default_factory=dict)
    detector_version: str = DETECTOR_VERSION


def stable_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def pseudonym(username: str, salt: str) -> str:
    import hmac
    if not salt:
        raise ValueError("A private, nonempty pseudonym salt is required")
    return hmac.new(salt.encode(), username.casefold().encode(), hashlib.sha256).hexdigest()[:24]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False) + "\n")
    temporary.replace(path)


def write_records(path: Path, records: Iterable[Any]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w") as stream:
        for record in records:
            value = asdict(record) if hasattr(record, "__dataclass_fields__") else record
            stream.write(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
            count += 1
    return count


def read_records(path: Path, record_type: type | None = None) -> Iterator[Any]:
    with path.open() as stream:
        for line in stream:
            value = json.loads(line)
            yield record_type(**value) if record_type else value
