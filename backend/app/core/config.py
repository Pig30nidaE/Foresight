from pydantic import Field, computed_field
from pydantic_settings import BaseSettings
from typing import List
from pathlib import Path

# config.py는 backend/app/core/ 에 위치 → 3단계 위가 프로젝트 루트
_ROOT_ENV = Path(__file__).resolve().parent.parent.parent.parent / ".env"


class Settings(BaseSettings):
    # API
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "Foresight"

    # CORS: 비어 있으면 기본(로컬 + 레거시 Vercel). 배포 시 콤마로 구분해 전부 나열.
    # 인증 쿠키/Authorization을 허용하므로 와일드카드("*")는 보안상 무시합니다.
    # 예: https://foresight.vercel.app,https://www.yourdomain.com,http://localhost:3000
    FORESIGHT_CORS_ORIGINS: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def ALLOWED_ORIGINS(self) -> List[str]:
        if self.FORESIGHT_CORS_ORIGINS.strip():
            return [
                x.strip()
                for x in self.FORESIGHT_CORS_ORIGINS.split(",")
                if x.strip() and x.strip() != "*"
            ]
        return [
            "http://localhost:3000",
            "https://foresight.vercel.app",
        ]

    # Game review resource budget; free reviews still run within server capacity.
    STOCKFISH_THREADS: int = Field(default=1, ge=1)
    STOCKFISH_HASH_MB: int = Field(default=128, ge=1)
    STOCKFISH_REVIEW_WORKERS: int = Field(default=8, ge=1)
    STOCKFISH_REVIEW_IDLE_SECONDS: int = Field(default=30, ge=0)
    STOCKFISH_CONCURRENT: int = Field(default=1, ge=0)
    STOCKFISH_REVIEW_MAX_NODES: int = Field(default=2_000_000, ge=1)

    # External APIs
    LICHESS_API_TOKEN: str = ""
    LICHESS_BASE_URL: str = "https://lichess.org/api"
    # Lichess 권장: 식별 가능한 User-Agent (https://lichess.org/api#section/Introduction/Rate-limiting)
    LICHESS_USER_AGENT: str = ""
    # 429 Too Many Requests 시 재시도 횟수 (간격은 Retry-After 또는 지수 백오프)
    LICHESS_MAX_RETRIES: int = 6
    CHESSDOTCOM_BASE_URL: str = "https://api.chess.com/pub"

    # Forum / PostgreSQL
    DATABASE_URL: str = ""
    # Alembic sync driver; if empty, derived from DATABASE_URL (asyncpg → psycopg2)
    DATABASE_URL_SYNC: str = ""
    # 선택: 관리형 Postgres idle 타임아웃 회피 등. 미설정 시 엔진 기본값(기존과 동일).
    DATABASE_POOL_RECYCLE_SECONDS: int | None = None
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # Persistent local data paths for single-VM deployments (OCI Always Free 등).
    # Empty values keep the historical backend/data/* paths.
    APP_DATA_DIR: str = ""
    LOCAL_UPLOADS_ENABLED: bool = False
    LOCAL_UPLOADS_DIR: str = ""
    LOCAL_UPLOADS_PUBLIC_BASE_URL: str = ""
    OPENING_TIER_CACHE_DIR: str = ""

    @property
    def opening_tier_cache_dir(self) -> Path:
        """Shared by the on-demand tiers, operator jobs and published Arena ranks."""
        if self.OPENING_TIER_CACHE_DIR.strip():
            return Path(self.OPENING_TIER_CACHE_DIR).expanduser()
        if self.APP_DATA_DIR.strip():
            return Path(self.APP_DATA_DIR).expanduser() / "opening_tier_cache"
        return Path(__file__).resolve().parents[2] / "data" / "opening_tier_cache"

    # Forum protected account policy (security-sensitive; configure via env in production)
    FORUM_PROTECTED_ADMIN_EMAIL: str = "admin@foresight.app"
    FORUM_PROTECTED_ADMIN_DISPLAY_NAME: str = "관리자"

    # HTTPS 역프록시 뒤 프로덕션에서만 HSTS 권장. 0이면 헤더 미전송(로컬·HTTP와 동일 동작).
    SECURITY_HSTS_MAX_AGE: int = 0

    # false면 /docs, /redoc, /openapi.json 비활성화(배포 하드닝). 기본 true로 기존과 동일.
    API_DOCS_ENABLED: bool = True

    # HS256 — must match NextAuth AUTH_SECRET (same string) unless BRIDGE_JWT_SECRET is set.
    JWT_SECRET: str = ""
    # Optional: verify bridge tokens from Next /api/backend-jwt with this secret instead of JWT_SECRET.
    BRIDGE_JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60
    JWT_ISSUER: str = "foresight.local"

    # Optional remote object storage. OCI VM 운영에서는 기본적으로 LOCAL_UPLOADS_* 사용을 권장합니다.
    # Azure Blob (legacy/optional forum image upload)
    AZURE_STORAGE_CONNECTION_STRING: str = ""
    AZURE_STORAGE_CONTAINER: str = "forum-uploads"
    # Optional CDN / account URL prefix for public blobs, e.g. https://acct.blob.core.windows.net/container
    AZURE_STORAGE_PUBLIC_BASE_URL: str = ""

    # Supabase Storage (legacy/optional remote upload/cache mirror)
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "avatars"
    # Optional explicit public base URL. If empty, SUPABASE_URL 기반 기본 public URL을 사용.
    SUPABASE_STORAGE_PUBLIC_BASE_URL: str = ""

    # Signup email verification (SMTP). If SMTP_HOST is empty, code request returns 503.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_USE_TLS: bool = True

    # 미완료 가입자 자동 정리: signup_completed=False이고 이 시간 이상 경과한 유저 삭제 (시간 단위, 기본 24시간)
    INCOMPLETE_SIGNUP_CLEANUP_HOURS: int = 24

    class Config:
        env_file = str(_ROOT_ENV)
        case_sensitive = True
        # allow unrelated env vars (e.g. NEXT_PUBLIC_API_URL) without failing
        extra = "ignore"


settings = Settings()
