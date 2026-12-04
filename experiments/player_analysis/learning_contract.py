"""Shared pre-decision learning rows; outcomes and played moves are never features."""
from __future__ import annotations

import math
from .contracts import stable_hash

FEATURE_NAMES = (
    "actor_rating", "opponent_rating", "actor_rating_missing", "opponent_rating_missing",
    "log_base_seconds", "log_increment_seconds", "clock_fraction", "clock_missing",
    "log_ply", "material_balance", "total_material", "legal_moves", "in_check",
    "piece_count", "iqp_actor", "iqp_opponent", "time_pressure", "time_pressure_unknown",
)
FEATURE_SCHEMA = "pre-decision-numeric-v1"
SITUATION_NAMES = ("time_pressure", "iqp_actor", "iqp_opponent")
ROW_REQUIRED = {"row_id", "revision_id", "source_game_id", "actor", "partition", "features", "label",
                "selection_probability", "before_fen", "actual_uci", "started_at", "time_class", "rating_band"}


def validate_rows(rows: list[dict], *, allow_test: bool = False) -> None:
    seen = set()
    for row in rows:
        if not ROW_REQUIRED <= row.keys():
            raise ValueError("Learning row missing required contract fields")
        if row["row_id"] in seen:
            raise ValueError("Duplicate learning row")
        seen.add(row["row_id"])
        if set(row["features"]) != set(FEATURE_NAMES):
            raise ValueError("Feature schema mismatch; post-decision or unknown feature")
        if any(not math.isfinite(row["features"][name]) for name in FEATURE_NAMES):
            raise ValueError("Features must be finite with explicit missing indicators")
        if row["label"] not in (0, 1) or not 0 < row["selection_probability"] <= 1:
            raise ValueError("Invalid label or inclusion probability")
        if row["partition"].startswith("test") and not allow_test:
            raise ValueError("Final test is sealed until adoption gates are frozen")


def row_features(rows: list[dict]) -> list[list[float]]:
    return [[row["features"][name] for name in FEATURE_NAMES] for row in rows]


def dataset_identity(rows: list[dict]) -> str:
    return stable_hash({"schema": FEATURE_SCHEMA, "rows": rows})
