# 게시판(Forum) · OAuth · DB 설정 — 해야 할 일 전체 정리

이 문서는 **체스 게시판**, **NextAuth(Google·Discord)**, **PostgreSQL**, **Oracle VM 로컬 업로드 저장소**를 쓰기 위해 **직접 구성해야 하는 항목**을 순서대로 모았습니다.  
코드는 이미 저장소에 포함되어 있으며, 아래 **인프라·콘솔·환경 변수**는 운영자(본인)가 채워 넣어야 합니다.

---

## 0. 증상으로 원인 찾기

| 증상 | 의미 | 조치 방향 |
|------|------|-----------|
| `GET /api/v1/forum/posts` → **503** | DB 미연결 | 루트 `.env`에 `DATABASE_URL` 설정, 마이그레이션 실행 |
| `GET /api/backend-jwt` → **401** | 미로그인 | OAuth 로그인 완료 후 다시 시도 |
| `GET /api/v1/forum/...` → **401** (Bearer 필요한 API) | 토큰 없음/만료 | 로그인 상태 유지, `AUTH_SECRET`/`JWT_SECRET` 일치 확인 |
| 이미지 업로드 URL이 `/uploads/...` 로 저장됨 | public base URL 미설정 | Oracle VM 운영에서는 `LOCAL_UPLOADS_PUBLIC_BASE_URL=https://<API_DOMAIN>` 설정 |

글 목록이 비어 있는 것은 **200 + 빈 배열**이지 503이 아닙니다.

---

## 1. PostgreSQL 준비

1. **로컬 개발**: Docker로 Postgres를 띄우거나, Homebrew/설치본 등으로 인스턴스를 만듭니다.
2. **Oracle VM 운영**: `docker-compose.oracle.yml`의 `db` 서비스(Postgres 16)를 사용합니다. Postgres 포트는 VM 외부에 공개하지 않습니다.

**백엔드용 연결 문자열 형식 (async):**

```text
postgresql+asyncpg://USER:PASSWORD@HOST:5432/DBNAME
```

Oracle VM 내부 Docker 네트워크에서 Postgres에 붙을 때는 TLS 파라미터가 필요하지 않습니다. 외부 관리형 DB를 쓰는 경우에만 해당 사업자의 TLS 요구사항을 따릅니다.

---

## 2. DB 스키마 마이그레이션 (Alembic)

저장소 루트에 `DATABASE_URL`이 잡힌 상태에서:

```bash
cd backend
alembic -c alembic.ini upgrade head
```

- `DATABASE_URL_SYNC`를 비우면 Alembic이 `+asyncpg`를 제거한 **동기** URL로 마이그레이션합니다 (`psycopg2-binary` 사용).  
- 한 번만 성공하면 이후 배포 시에도 같은 명령(또는 CI 단계)으로 갱신합니다.

---

## 3. OAuth 앱 등록 (Google · Discord)

코드는 **환경 변수가 있을 때만** 해당 프로바이더를 켭니다. 콘솔에서 앱을 만들고 **리디렉트 URI**를 정확히 맞춰야 합니다.

### 3.1 Google Cloud

1. [Google Cloud Console](https://console.cloud.google.com/) → 프로젝트 선택 또는 생성.  
2. **API 및 서비스** → **사용자 인증 정보** → **OAuth 2.0 클라이언트 ID** 만들기 (유형: 웹 애플리케이션).  
3. **승인된 리디렉션 URI**에 다음을 추가 (환경마다 모두 추가):

   | 환경 | URI 예시 |
   |------|----------|
   | 로컬 Next | `http://localhost:3000/api/auth/callback/google` |
   | Docker 프론트가 3000이면 동일 | 위와 같음 |
   | Vercel 프로덕션 | `https://<프로젝트>.vercel.app/api/auth/callback/google` |
   | 커스텀 도메인 | `https://yourdomain.com/api/auth/callback/google` |

4. **클라이언트 ID** → `AUTH_GOOGLE_ID`, **클라이언트 보안 비밀번호** → `AUTH_GOOGLE_SECRET`.

### 3.2 Discord

1. [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**.  
2. **OAuth2** → **Redirects**에 추가:

   | 환경 | URI 예시 |
   |------|----------|
   | 로컬 | `http://localhost:3000/api/auth/callback/discord` |
   | Vercel | `https://<프로젝트>.vercel.app/api/auth/callback/discord` |
   | 커스텀 도메인 | `https://yourdomain.com/api/auth/callback/discord` |

3. **Client ID** → `AUTH_DISCORD_ID`, **Client Secret** → `AUTH_DISCORD_SECRET`.

### 3.3 공통 비밀 — `AUTH_SECRET`

- 터미널에서: `openssl rand -base64 32`  
- 생성한 값을 **`AUTH_SECRET`**(프론트)과 **`JWT_SECRET`**(백엔드)에 **동일하게** 넣습니다.  
- 없으면 Auth.js 세션(`/api/auth/session`)이 실패하고, API용 JWT(`/api/backend-jwt`)도 맞지 않습니다.

---

## 4. 환경 변수 정리

### 4.1 프로젝트 루트 `.env` (권장)

백엔드 [`config.py`](../backend/app/core/config.py)는 **프로젝트 루트**의 `.env`를 읽습니다.  
`docker-compose`는 루트 `.env`를 백엔드·프론트 컨테이너 모두에 넘깁니다.

| 변수 | 필수 | 설명 |
|------|------|------|
| `DATABASE_URL` | 게시판 필수 | `postgresql+asyncpg://...` |
| `JWT_SECRET` | 게시판 API 인증 필수 | **`AUTH_SECRET`과 동일** |
| `FORESIGHT_CORS_ORIGINS` | 배포 시 권장 | 예: `https://xxx.vercel.app,http://localhost:3000` |
| `LOCAL_UPLOADS_ENABLED` | Oracle VM 운영 | `true` |
| `LOCAL_UPLOADS_DIR` | Oracle VM 운영 | 예: `/data/forum_uploads` |
| `LOCAL_UPLOADS_PUBLIC_BASE_URL` | Oracle VM 운영 | 예: `https://api.example.com` |
| `OPENING_TIER_CACHE_DIR` | Oracle VM 운영 | 예: `/data/opening_tier_cache` |
| `SUPABASE_*` / `AZURE_STORAGE_*` | 선택 | 레거시 원격 저장소를 계속 쓸 때만 |
| `AUTH_SECRET` | 프론트(Auth.js) | Docker로 프론트 띄울 때 루트 `.env`에 두면 주입됨 |
| `AUTH_URL` | 배포 시 권장 | 예: `http://localhost:3000` / `https://xxx.vercel.app` |
| `AUTH_TRUST_HOST` | 권장 | `true` |
| `AUTH_GOOGLE_ID` / `AUTH_GOOGLE_SECRET` | Google 로그인 시 | |
| `AUTH_DISCORD_ID` / `AUTH_DISCORD_SECRET` | Discord 로그인 시 | |
| `FORESIGHT_API_URL` 또는 `NEXT_PUBLIC_API_URL` | 프론트→API | 예: `http://localhost:8000/api/v1` |

전체 키 이름은 이 문서의 표와 섹션 예시를 기준으로 설정하세요.

### 4.2 `frontend/.env.local` (로컬에서 `npm run dev`만 쓸 때)

Next.js는 기본적으로 여기를 읽습니다. Docker를 쓰지 않고 프론트만 로컬로 띄우면 **여기에 Auth·API URL**을 넣는 것이 편합니다.

- `frontend/.env.local` 파일에 필요한 값을 직접 설정  
- `AUTH_SECRET`, `AUTH_URL`, OAuth 키, `FORESIGHT_API_URL` 등

### 4.3 Vercel (프로덕션 프론트)

프로젝트 → **Settings → Environment Variables**에 예를 들어:

- `FORESIGHT_API_URL` = `https://<Oracle API domain>/api/v1`  
- `AUTH_SECRET`, `AUTH_URL`, `AUTH_TRUST_HOST=true`  
- `AUTH_GOOGLE_*`, `AUTH_DISCORD_*`  
- (Preview도 쓰면 Preview 환경에 동일 또는 스테이징 URL)

변경 후 **Redeploy** 필수.

### 4.4 Oracle VM (API + DB)

- `make oracle-env`로 `deploy/oracle/.env.oracle` 생성
- `POSTGRES_PASSWORD`, `JWT_SECRET`, `FORESIGHT_CORS_ORIGINS`, `FORESIGHT_API_HOST` 설정
- `make oracle-up`으로 Postgres, 백엔드, Caddy 시작
- `https://<API_DOMAIN>/health` 확인

자세한 흐름은 [oracle-vm-deployment.md](./oracle-vm-deployment.md)를 참고하세요.

---

## 5. Oracle VM 로컬 업로드 저장소

Oracle VM 운영 Compose는 다음 volume을 사용합니다.

| Volume | 용도 |
|--------|------|
| `oracle_uploads` | 게시판/프로필 업로드 이미지 |
| `oracle_opening_cache` | 오프닝 티어 캐시 |
| `oracle_pgdata` | PostgreSQL 데이터 |

`LOCAL_UPLOADS_PUBLIC_BASE_URL`은 반드시 `https://<API_DOMAIN>`처럼 브라우저에서 접근 가능한 값을 넣습니다. 업로드 파일은 FastAPI의 `/uploads/...`로 제공됩니다.

---

## 6. 실행 후 검증 체크리스트

- [ ] `https://.../health` 또는 `http://localhost:8000/health` → 200  
- [ ] `GET /api/v1/forum/posts?limit=20` → **200** (빈 목록이어도 됨). **503이면 `DATABASE_URL`·마이그레이션 확인**  
- [ ] 브라우저에서 **로그인** 후 `/api/backend-jwt` → **200 + token** (401이면 세션·OAuth·`AUTH_SECRET` 확인)  
- [ ] 게시판에서 글 작성·댓글·좋아요 동작  
- [ ] 이미지 업로드 후 본문에 `![](https://<API_DOMAIN>/uploads/...)` 로 표시되는지  

---

## 7. 관련 파일 (참고만)

| 구분 | 경로 |
|------|------|
| Forum API | `backend/app/api/routes/forum.py` |
| DB 세션 / 503 조건 | `backend/app/api/deps.py`, `backend/app/db/session.py` |
| Auth 설정 | `frontend/src/auth.ts` |
| API JWT 발급 | `frontend/src/app/api/backend-jwt/route.ts` |
| 공통 시크릿 헬퍼 | `frontend/src/auth/authSecret.ts` |
| 마이그레이션 | `backend/alembic/` |

---

## 8. 한 줄 요약

1. **Postgres** 만들고 **`DATABASE_URL` + `alembic upgrade head`**.  
2. **`AUTH_SECRET` = `JWT_SECRET`** 로 맞추기.  
3. **Google / Discord** 개발자 콘솔에 **콜백 URL** 등록 후 ID/Secret을 env에 넣기.  
4. **CORS**에 프론트 origin 넣기.  
5. Oracle VM에서는 `LOCAL_UPLOADS_*`를 설정하고 Docker volume 백업 정책을 둡니다.  

이 순서를 끝내면 503(미설정 DB)·401(미로그인) 없이 게시판을 쓸 수 있습니다.
