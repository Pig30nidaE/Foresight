"""Bind a review to exactly the provider game returned by the records API."""
from datetime import datetime
import hashlib
import hmac
import json
from typing import Literal

from pydantic import BaseModel

from app.core.config import settings
from app.models.schemas import GameSummary, Platform


class ReviewSource(BaseModel):
    white: str
    black: str
    perspective: Literal["white", "black"]
    rating_white: int | None
    rating_black: int | None
    # Only for the queried perspective. Older signed records have no delta.
    rating_change: int | None = None
    time_class: str
    played_at: datetime | None
    opening: str | None

    def color_for(self, username: str | None) -> str | None:
        if not username:
            return None
        name = username.casefold()
        white = self.white.casefold() == name
        black = self.black.casefold() == name
        if white == black:
            return None
        return "white" if white else "black"


def _signature(platform: Platform, game_id: str, pgn_hash: str, metadata: str) -> str | None:
    # Do not make the public records endpoint depend on authentication being configured.
    secret = settings.BRIDGE_JWT_SECRET.strip() or settings.JWT_SECRET.strip()
    if not secret:
        return None
    key = hmac.digest(secret.encode(), b"foresight/provider-review/v1", "sha256")
    message = json.dumps([platform.value, game_id, pgn_hash, metadata], separators=(",", ":"))
    return hmac.new(key, message.encode(), "sha256").hexdigest()


def sign_review_game(game: GameSummary, username: str) -> str | None:
    if not game.game_id or not game.pgn:
        return None
    source = ReviewSource(
        white=game.white, black=game.black,
        perspective="black" if username.casefold() == game.black.casefold() else "white",
        rating_white=game.rating_white if game.rated is not False else None,
        rating_black=game.rating_black if game.rated is not False else None,
        rating_change=game.rating_change if game.platform == Platform.lichess and game.rated is not False else None,
        time_class=game.time_class, played_at=game.played_at or None, opening=game.opening_name,
    )
    metadata = source.model_dump_json()
    signature = _signature(game.platform, game.game_id, hashlib.sha256(game.pgn.encode()).hexdigest(), metadata)
    return f"{signature}.{metadata}" if signature else None


def verify_review_game(
    proof: str, platform: Platform | None, game_id: str, pgn_hash: str,
) -> ReviewSource | None:
    signature, _, metadata = proof.partition(".")
    if not platform or not game_id or not metadata or len(signature) != 64 or not signature.isascii():
        return None
    expected = _signature(platform, game_id, pgn_hash, metadata)
    if not expected or not hmac.compare_digest(expected, signature):
        return None
    return ReviewSource.model_validate_json(metadata)
