from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.schemas import Platform

ChesscomUsername = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=3, max_length=25, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]+[A-Za-z0-9]$",
)]
LichessUsername = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=2, max_length=30, pattern=r"^[A-Za-z][A-Za-z0-9_-]*[A-Za-z0-9]$",
)]
_COUNTRIES = frozenset("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS
MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU
RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA
UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split())


def _country_code(value: str) -> str:
    code = value.strip().upper()
    if code not in _COUNTRIES:
        raise ValueError("Invalid ISO 3166-1 alpha-2 country code")
    return code


CountryCode = Annotated[str, AfterValidator(_country_code)]
_UNLOCKS = {
    "tactician": 0, "navigator": 1, "strategist": 3, "collector": 4,
    "forest": 0, "orbit": 1, "maple": 3,
    "brass": 0, "moonlight": 1, "ruby": 3,
    "swan": 0, "lapis": 1, "phoenix": 3,
    "knight": 0, "crown": 1, "rook": 3, "quill": 4,
}


class ProfileCustomization(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Literal["tactician", "navigator", "strategist", "collector"] = "tactician"
    background: Literal["forest", "orbit", "maple"] = "forest"
    frame: Literal["brass", "moonlight", "ruby"] = "brass"
    quill: Literal["swan", "lapis", "phoenix"] = "swan"
    badges: list[Literal["knight", "crown", "rook", "quill"]] = Field(default=["knight"], max_length=4)

    @field_validator("badges")
    @classmethod
    def distinct_badges(cls, badges: list[str]) -> list[str]:
        if len(set(badges)) != len(badges):
            raise ValueError("Duplicate badge")
        return badges

    @property
    def required_cards(self) -> int:
        return max(_UNLOCKS[item] for item in (self.title, self.background, self.frame, self.quill, *self.badges))


class BrilliantCardItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    ply: int
    move_number: int
    color: Literal["white", "black"]
    san: str
    uci: str
    fen_before: str
    fen_after: str
    opening: str | None
    collected_at: datetime


class BrilliantCardList(BaseModel):
    items: list[BrilliantCardItem]
    total: int


class ReportDrill(BaseModel):
    saved_game_id: UUID
    game_id: str
    played_at: datetime
    opponent: str
    color: Literal["white", "black"]
    ply: int
    move_number: int
    san: str
    tier: Literal["mistake", "miss", "blunder"]
    fen: str
    solution: list[str]
    missed_check: bool


class ClockBucket(BaseModel):
    bucket: Literal["30+", "10-29", "<10"]
    moves: int = 0
    mistakes: int = 0


class OpeningRecord(BaseModel):
    name: str
    games: int = 0
    wins: int = 0


class AnalysisReport(BaseModel):
    platform: Platform | None
    days: int
    time_control: str | None
    rating: int | None
    rating_change: int | None
    games: int
    wins: int
    draws: int
    losses: int
    clock_buckets: list[ClockBucket]
    openings: list[OpeningRecord]
    mistakes: int
    missed_checks: int
    drills: list[ReportDrill]
