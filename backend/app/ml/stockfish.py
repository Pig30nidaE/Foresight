"""Resolve the UCI executable consistently for all backend chess analysis."""
from __future__ import annotations

import os
from pathlib import Path
import shutil


_LOCAL_ENGINE = Path(__file__).resolve().parents[3] / ".cache/stockfish/stockfish"


def find_stockfish() -> str:
    configured = os.environ.get("STOCKFISH_PATH")
    if configured:
        return configured
    if _LOCAL_ENGINE.is_file() and os.access(_LOCAL_ENGINE, os.X_OK):
        return str(_LOCAL_ENGINE)
    installed = shutil.which("stockfish")
    if installed:
        return installed
    for candidate in ("/usr/games/stockfish", "/opt/homebrew/bin/stockfish", "/usr/local/bin/stockfish", "/usr/bin/stockfish"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return "stockfish"
