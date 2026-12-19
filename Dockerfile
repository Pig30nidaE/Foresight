FROM python:3.11-slim AS stockfish-builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY backend/scripts/build-stockfish.sh /tmp/build-stockfish.sh
ARG STOCKFISH_ARCH=native
RUN STOCKFISH_ARCH="$STOCKFISH_ARCH" sh /tmp/build-stockfish.sh /usr/games/stockfish

FROM python:3.11-slim

WORKDIR /app

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STOCKFISH_PATH=/usr/games/stockfish

RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=stockfish-builder /usr/games/ /usr/games/

COPY backend/requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip==26.3.1 setuptools==84.2.1 \
    && pip install --no-cache-dir -r requirements.txt

# The pinned loader verifies the release checksum before extraction.
ENV CHESSIMG2POS_V2_WEIGHTS=/opt/chessimg2pos
RUN python -c "import os, shutil; from chessimg2pos.v2.weights import download_v2_onnx; shutil.move(download_v2_onnx(), os.environ['CHESSIMG2POS_V2_WEIGHTS'])"

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /data/forum_uploads /data/opening_tier_cache \
    && chown -R appuser:appuser /data
COPY --chown=appuser:appuser backend/ .
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
