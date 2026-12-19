import re
from typing import Any

from app.models.schemas import validate_stored_text

_SQUARE = re.compile(r"[a-h][1-8]")
_PLY = re.compile(r"0|[1-9][0-9]{0,3}")

ALLOWED_HIGHLIGHT_COLORS: frozenset[str] = frozenset(
    {
        "rgba(255,220,100,0.45)",
        "rgba(100,180,255,0.45)",
        "rgba(255,100,100,0.45)",
        "rgba(180,255,180,0.45)",
    }
)

_MAX_KEYS = 64
_MAX_EMOJI_LEN = 8
_MAX_BY_PLY_BUCKETS = 400
_MAX_PLY_NUM = 2000


def _validate_highlight_map(src: Any) -> dict[str, str]:
    if src is None:
        return {}
    if not isinstance(src, dict):
        raise ValueError("board_annotations.highlights must be an object")
    if len(src) > _MAX_KEYS:
        raise ValueError("Too many highlight squares")
    for k, v in src.items():
        if not isinstance(k, str) or not _SQUARE.fullmatch(k):
            raise ValueError("Invalid square key")
        if not isinstance(v, str) or v not in ALLOWED_HIGHLIGHT_COLORS:
            raise ValueError("Invalid highlight color")
    return src


def _validate_emoji_map(src: Any) -> dict[str, str]:
    if src is None:
        return {}
    if not isinstance(src, dict):
        raise ValueError("board_annotations.emojis must be an object")
    if len(src) > _MAX_KEYS:
        raise ValueError("Too many emoji squares")
    for k, v in src.items():
        if not isinstance(k, str) or not _SQUARE.fullmatch(k):
            raise ValueError("Invalid square key")
        if not isinstance(v, str) or len(v) > _MAX_EMOJI_LEN or not v.strip():
            raise ValueError("Invalid emoji value")
        validate_stored_text(v)
    return src


def _layer(raw: dict) -> dict[str, dict[str, str]]:
    return {
        "highlights": _validate_highlight_map(raw.get("highlights")),
        "emojis": _validate_emoji_map(raw.get("emojis")),
    }


def validate_board_annotations_payload(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize and validate board_annotations JSON. Returns None if raw is None."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("board_annotations must be a JSON object")

    result: dict[str, Any] = _layer(raw)
    by_ply = raw.get("byPly")
    if by_ply is None:
        return result
    if not isinstance(by_ply, dict):
        raise ValueError("board_annotations.byPly must be an object")
    if len(by_ply) > _MAX_BY_PLY_BUCKETS:
        raise ValueError("Too many byPly entries")
    if by_ply:
        layers = {}
        for key, layer in by_ply.items():
            # Replay looks up String(index), not numeric aliases like "01".
            if not isinstance(key, str) or not _PLY.fullmatch(key) or int(key) > _MAX_PLY_NUM:
                raise ValueError("Invalid ply index")
            if not isinstance(layer, dict):
                raise ValueError("byPly layer must be an object")
            layers[key] = _layer(layer)
        result["byPly"] = layers
    return result
