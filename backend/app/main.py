import errno
import logging
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.limiter import limiter
from app.core.logging_config import access_route, configure_logging
from app.db.session import engine as db_engine
from app.shared.image_validation import BOARD_IMAGE_BYTES, IMAGE_BYTES, UploadBodyLimit
from app.shared.services.lichess import LichessRateLimitedError
from app.shared.services.incomplete_signup_cleanup import start_incomplete_signup_cleanup_task, stop_incomplete_signup_cleanup_task
from app.api.routes import player, games, analysis, stats, engine, opening_tier, forum, game_analysis, profile
from app.features.arena.api import router as arena_router
from app.features.arena.opening_jobs import opening_jobs
from app.shared.services import opening_db

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load local positions; Explorer collection requires an operator request or schedule."""
    count = await opening_db.load_opening_db()
    logger.info("[Startup] Opening DB 준비 완료 — %d개 ECO 코드", count)
    async with AsyncExitStack() as resources:
        if db_engine is not None:
            resources.push_async_callback(db_engine.dispose)
        task = await start_incomplete_signup_cleanup_task()
        _app.state.incomplete_signup_cleanup_task = task
        resources.push_async_callback(stop_incomplete_signup_cleanup_task, task)
        game_analysis.start_review_engines()
        resources.callback(game_analysis.stop_review_engines)
        await resources.enter_async_context(opening_jobs.lifespan())
        yield


app = FastAPI(
    title="Foresight API",
    description="체스 유저를 위한 분석 플랫폼",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.API_DOCS_ENABLED else None,
    redoc_url="/redoc" if settings.API_DOCS_ENABLED else None,
    openapi_url="/openapi.json" if settings.API_DOCS_ENABLED else None,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def _default_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def _configured_uploads_dir() -> Path:
    if settings.LOCAL_UPLOADS_DIR.strip():
        return Path(settings.LOCAL_UPLOADS_DIR).expanduser()
    if settings.APP_DATA_DIR.strip():
        return Path(settings.APP_DATA_DIR).expanduser() / "forum_uploads"
    return _default_data_dir() / "forum_uploads"


_LOCAL_UPLOADS_DIR = _configured_uploads_dir()
_LOCAL_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(_LOCAL_UPLOADS_DIR)), name="uploads")
app.add_middleware(UploadBodyLimit, limits={
    "/api/v1/upload": IMAGE_BYTES,
    "/api/v1/forum/upload": IMAGE_BYTES,
    "/api/v1/forum/recognize-board": BOARD_IMAGE_BYTES,
})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    try:
        response = await call_next(request)
    finally:
        access_route.set(getattr(request.scope.get("route"), "path", "<unmatched>"))
    # Anonymous responses can contain revocable content or a signed game.
    # The legacy forum profile URL is outside the private profile router.
    if "authorization" in request.headers or request.scope.get("endpoint") in (
        forum.get_shared_draft, forum.get_user_public_profile, games.get_recent_games,
    ):
        cache = "private, no-store"
        if "no-transform" in response.headers.get("Cache-Control", ""):
            cache += ", no-transform"
        response.headers["Cache-Control"] = cache
    elif response.status_code >= 400:
        response.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/uploads/"):
        response.headers["Cache-Control"] = "private, no-cache"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()",
    )
    response.headers.setdefault("X-Frame-Options", "DENY")
    if settings.SECURITY_HSTS_MAX_AGE > 0:
        response.headers.setdefault(
            "Strict-Transport-Security",
            f"max-age={settings.SECURITY_HSTS_MAX_AGE}; includeSubDomains",
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    # In addition to input/ctx, FastAPI puts user-supplied dictionary keys in
    # loc. A bad key and its value can produce separate errors for the same path.
    errors = exc.errors()
    invalid_keys = {
        tuple(item["loc"][:-1]) for item in errors
        if item["type"] != "extra_forbidden" and item["loc"] and item["loc"][-1] == "[key]"
    }
    detail = []
    for item in errors:
        loc = item["loc"]
        if item["type"] == "extra_forbidden":
            loc = loc[:-1]
        elif loc and loc[-1] == "[key]":
            loc = loc[:-2]
        elif invalid_keys and tuple(loc) in invalid_keys:
            continue
        detail.append({"type": item["type"], "loc": loc, "msg": item["msg"]})
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(OperationalError)
@app.exception_handler(PoolTimeout)
@app.exception_handler(OSError)
async def connection_error(_request: Request, exc: OperationalError | PoolTimeout | OSError):
    if isinstance(exc, OSError) and exc.errno not in (errno.ECONNREFUSED, errno.EADDRNOTAVAIL):
        raise exc
    logger.warning("Service connection failed: %s", type(exc).__name__)
    return JSONResponse(
        status_code=503,
        content={"detail": "Service temporarily unavailable"},
        headers={"Retry-After": "5"},
    )


# CORS 설정
# - allow_origins: 명시 허용 목록만 허용 (FORESIGHT_CORS_ORIGINS + 기본값)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

# 라우터 등록
app.include_router(player.router, prefix="/api/v1/player", tags=["Player"])
app.include_router(games.router, prefix="/api/v1/games", tags=["Games"])
app.include_router(analysis.router, prefix="/api/v1/analysis", tags=["Analysis"])
app.include_router(game_analysis.router, prefix="/api/v1/game-analysis", tags=["Game Analysis"])
app.include_router(arena_router, prefix="/api/v1/arena", tags=["AI Chess Arena"])
app.include_router(stats.router, prefix="/api/v1/stats", tags=["Stats"])
app.include_router(engine.router, prefix="/api/v1/engine", tags=["Engine"])
app.include_router(opening_tier.router, prefix="/api/v1/opening-tier", tags=["Opening Tier"])
app.include_router(profile.router, prefix="/api/v1", tags=["Profile"])
app.include_router(forum.router, prefix="/api/v1/forum", tags=["Forum"])


@app.exception_handler(LichessRateLimitedError)
async def lichess_rate_limit_handler(_request, exc: LichessRateLimitedError):
    """Lichess 429 → 클라이언트에 503과 안내 메시지 (내부 500 방지)."""
    return JSONResponse(
        status_code=503,
        content={"detail": str(exc)},
        headers={"Retry-After": str(exc.retry_after)},
    )


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok", "service": "Foresight API"}
