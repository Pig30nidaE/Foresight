import re
from enum import Enum
from typing import Annotated, Any, Optional, List

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StrictInt

_SURROGATE = re.compile(r"[\ud800-\udfff]")


def validate_stored_text(value: str) -> str:
    # JSON escapes can introduce both NUL and unpaired surrogates into otherwise
    # valid UTF-8. Neither can be stored in PostgreSQL text or JSONB.
    if "\x00" in value:
        raise ValueError("Text cannot contain a null character")
    if not value.isascii() and _SURROGATE.search(value):
        raise ValueError("Text must be valid Unicode")
    return value


StoredText = Annotated[str, AfterValidator(validate_stored_text)]


class Tier(str, Enum):
    S = "S"
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class OpeningTierEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    eco: str = Field(pattern=r"^[A-E][0-9]{2}$")
    name: StoredText = Field(pattern=r"\S")
    name_ko: StoredText
    tier: Tier
    white_wins: StrictInt = Field(ge=0)
    draws: StrictInt = Field(ge=0)
    black_wins: StrictInt = Field(ge=0)
    total_games: StrictInt = Field(gt=0)
    win_rate: float = Field(strict=True, ge=0, le=1)
    draw_rate: float = Field(strict=True, ge=0, le=1)
    tier_score: float = Field(strict=True)
    moves: list[StoredText] | None
    is_minor: StrictBool


class RatingBracket(BaseModel):
    lichess_rating: int
    chesscom_rating: int
    label_lichess: str
    label_chesscom: str


class Platform(str, Enum):
    chessdotcom = "chess.com"
    lichess = "lichess"


class PlayerProfile(BaseModel):
    username: str
    platform: Platform
    rating_rapid: Optional[int] = None
    rating_blitz: Optional[int] = None
    rating_bullet: Optional[int] = None
    country: Optional[str] = None
    avatar_url: Optional[str] = None
    joined: Optional[str] = None
    # 타임클래스별 누적 게임 수
    games_bullet: Optional[int] = None
    games_blitz: Optional[int] = None
    games_rapid: Optional[int] = None
    games_classical: Optional[int] = None
    # 클래시컬 레이팅 (Lichess 전용)
    rating_classical: Optional[int] = None
    # 가장 많이 플레이한 타임클래스 (자동 감지)
    preferred_time_class: Optional[str] = None


class GameResult(str, Enum):
    win = "win"
    loss = "loss"
    draw = "draw"


class GameSummary(BaseModel):
    game_id: str
    platform: Platform
    white: str
    black: str
    result: GameResult
    time_class: str  # bullet, blitz, rapid, classical
    opening_eco: Optional[str] = None
    opening_name: Optional[str] = None
    pgn: Optional[str] = None
    played_at: Optional[str] = None
    url: Optional[str] = None
    # 추가 필드 (전적 UI용)
    rating_white: Optional[int] = None
    rating_black: Optional[int] = None
    rated: Optional[bool] = None
    final_fen: Optional[str] = None
    rating_change: Optional[int] = None  # queried player's change, not difference from opponent
    accuracy: Optional[float] = None
    review_proof: Optional[str] = None
    cp_evals: Optional[List[Optional[float]]] = None  # 수별 centipawn eval
    # Lichess /api/games/user … evals=true 일 때 NDJSON의 analysis 배열 (수별 엔진 판정 등)
    move_analysis: Optional[List[Any]] = None


class OpeningStats(BaseModel):
    eco: str
    name: str
    games: int
    wins: int
    losses: int
    draws: int
    win_rate: float


class PerformanceSummary(BaseModel):
    username: str
    platform: Platform
    time_class: str
    total_games: int
    wins: int
    losses: int
    draws: int
    win_rate: float
    top_openings: List[OpeningStats] = []
