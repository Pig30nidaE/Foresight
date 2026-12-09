# Foresight

체스 분석 + 커뮤니티 기능을 제공하는 풀스택 프로젝트입니다.

- Frontend: Next.js (App Router), TypeScript
- Backend: FastAPI, SQLAlchemy, Alembic
- Infra(로컬): Docker Compose + Makefile

## 빠른 시작 (권장)

1. 환경 변수 준비

```bash
cp .env.template .env
```

1. 개발 스택 실행

```bash
make up
```

1. 로그 확인

```bash
make logs
```

1. 접속

- Frontend: <http://localhost:3000>
- Backend API: <http://localhost:8000>
- Health: <http://localhost:8000/health>

## 디자인 통합 로컬 MVP

`integration/local-design-mvp`에서 `/`는 디자인 시안의 픽셀 나이트 홈입니다. **AI 대국**은 `/arena`, **모델 비교**는 `/arena/compare`, **게임 리뷰**는 `/game-analysis`의 실제 기능으로 연결됩니다. 리뷰에서는 Chess.com 선수의 기보를 찾고 로그인 후 Stockfish 분석을 실행합니다.

`/design/screens`는 별도의 시안 모음입니다. 이 경로의 예시 대국·순위·작성 폼은 실제 경기 기록이나 게시물을 만들지 않습니다. 연구 PR의 코드와 산출물은 `research-local/`에 분리해 앱에서 제공하지 않습니다.

기존 통합 환경 파일과 DB를 그대로 사용하려면 저장소 루트에서 실행하세요.

```bash
FORESIGHT_BACKEND_ENV=.env.integration.local docker compose \
  -p foresight-integration --env-file .env.integration.local up -d --build --wait
```

## AI 체스 대국 (로컬)

`.env`에 `OPENAI_API_KEY`를 설정하고 `docker compose up -d --build`를 실행한 뒤 <http://localhost:3000/arena>에서 대국을 시작합니다. 로그인은 필요하지 않으며 모델 호출에 요금이 발생하므로 첫 점검은 최대 2~4회로 제한하세요. 키는 브라우저나 `NEXT_PUBLIC_*` 변수에 넣지 마세요.

각 모델에는 현재 FEN, UCI 기보, 남은 시간과 자기 색의 공개 계획만 전달합니다. 불법수와 형식 오류는 재시도하며 엔진 평가는 승패나 착수에 영향을 주지 않습니다. 새 경기는 양측 각각 30분, 증분 없는 30+0 시계를 사용합니다. 공급자 장애나 호출 한도 소진은 승패 없는 중단입니다. Sol/Astra는 `OPENAI_ARENA_MODEL_ALLOWLIST`에 명시한 경우에만 선택할 수 있습니다.

<http://localhost:3000/arena/compare>에서 Lichess 표본의 인기 오프닝 30개 중 하나를 추첨해 색을 바꾼 두 경기를 시작하거나, 특정 국면에서 한 수 실험을 할 수 있습니다. 관전 화면에는 공개 추론 요약, 모델별 후보 수순과 별도의 엔진 예상 수순이 표시됩니다.

경기 등록은 `POST /api/v1/arena/matches`, 관전은 `GET /api/v1/arena/matches/{id}` 및 `GET /api/v1/arena/matches/{id}/stream?after=<seq>`를 사용합니다. 백엔드와 같은 DB를 쓰는 `python -m app.features.arena.worker` 프로세스가 경기를 실행합니다. 워커는 한 개만 실행하며 `ARENA_MATCH_CONCURRENCY=2`로 서로 다른 두 경기를 동시에 처리할 수 있습니다. 중단된 경기는 재시작 시 `interrupted`로 마감합니다. SSE 프록시 버퍼링은 꺼야 합니다.

로컬 Compose는 백엔드와 프론트 포트를 루프백에만 공개하고 `ARENA_LOCAL_CONTROL=1`을 설정합니다. 이 상태로 외부 터널이나 리버스 프록시를 연결하지 마세요. 배포 기본값은 관전 전용이며, 원격 생성은 신뢰할 서버가 `ARENA_OPERATOR_TOKEN`을 Bearer 토큰으로 전달해야 합니다. 토큰을 설정하면 로컬 무인증 생성도 꺼집니다. 공개 관전 URL에는 모델의 공개 요약과 기보가 포함됩니다.

### Stockfish 최적화 빌드

Docker 백엔드 이미지는 Stockfish 18을 대상 CPU에서 프로파일 최적화(PGO) 빌드합니다. 배포할 CPU와 다른 환경에서 이미지를 빌드할 때는 해당 CPU가 지원하는 `STOCKFISH_ARCH` 빌드 인자를 지정하세요.
Compose는 엔진 간 NNUE 공유에 필요한 `/dev/shm` 상한을 512MiB로 설정합니다. 리뷰 작업자 수는 `STOCKFISH_REVIEW_WORKERS`로 조정할 수 있으며, 실제 처리시간과 메모리 사용량은 배포 CPU에서 검증해야 합니다. 완료된 게임 리뷰의 엔진 프로세스는 기본 30초 동안 재사용할 수 있으며, `STOCKFISH_REVIEW_IDLE_SECONDS=0`으로 유휴 엔진 보존을 끌 수 있습니다.

Docker 없이 로컬 백엔드를 실행한다면 macOS의 Xcode Command Line Tools 또는 Linux의 C++ 컴파일러, Make, curl을 준비한 뒤 다음 명령을 실행합니다.

```bash
sh backend/scripts/build-stockfish.sh
```

기본 설치 위치는 `.cache/stockfish/stockfish`이며 백엔드를 다시 시작하면 자동으로 사용됩니다. `STOCKFISH_PATH` 환경 변수로 다른 실행 파일을 명시할 수 있습니다. 공식 Stockfish 소스와 NNUE의 SHA-256을 검증하며, GPL 라이선스와 소스 아카이브를 바이너리와 함께 보존합니다. Apple Silicon 로컬 빌드는 동일한 엔진 평가를 유지하는 해시 초기화·불변 NNUE 공유 최적화와 그 소스 패치를 포함합니다. 독립 검증용 수정 없는 엔진은 `STOCKFISH_DARWIN_REVIEW_OPTIMIZATIONS=0 sh backend/scripts/build-stockfish.sh .cache/stockfish/stockfish-official`로 빌드할 수 있습니다.

### 게임 리뷰 모델 프로토타입 (로컬)

백엔드 Python 의존성과 Stockfish가 준비된 상태에서 다음 명령을 실행합니다. 별도 로그인, PostgreSQL 또는 Next.js 서버는 필요하지 않습니다.

```bash
python3.11 experiments/game_review/prototype.py
```

<http://127.0.0.1:8765> 에서 PGN을 입력하거나 파일을 열고 Depth 12/18/24 중 하나를 선택합니다. 실제 게임 리뷰 모델의 빠른·정밀 결과, 양측 정확도, 수별 등급·추천 수순·보드 및 JSON 결과를 확인할 수 있습니다. 결과를 서버나 DB에 저장하지 않으며, 다른 포트를 사용하려면 `--port`를 지정합니다. 종료는 `Ctrl+C`입니다.

자신의 Chess.com 계정에서 분석 가능한 최신 Rapid 10경기를 예제로 추가하거나 갱신하려면 다음 명령을 실행한 뒤 프로토타입 페이지를 새로고침합니다.

```bash
python3.11 experiments/game_review/prototype_examples.py YOUR_CHESSCOM_USERNAME
```

개인 예제는 Git에서 제외되는 `.artifacts/game_review/prototype-examples.json`에 보관합니다.

## Windows / Make 미사용 환경

아래 커맨드로 동일하게 실행할 수 있습니다.

```bash
docker compose up -d --build
docker compose logs -f
```

중지는 아래 명령을 사용합니다.

```bash
docker compose down
```

## 자주 쓰는 명령

```bash
make help
make up
make down
make restart
make logs
make logs-backend
make logs-frontend
make db-migrate
make clean
```

## Oracle VM 배포 예시 (미전환)

Oracle VM 이전은 계획으로만 검토했습니다. 현재 운영 서버는 비용 문제로 중단되어 있으며 향후 AWS로 이전할 예정입니다. 아래는 Oracle을 선택했을 때의 참고 절차입니다.

```bash
make oracle-env
# deploy/oracle/.env.oracle 값을 실제 도메인/시크릿으로 수정
make oracle-up
make oracle-logs
```

Vercel에는 `FORESIGHT_API_URL=https://<API_DOMAIN>/api/v1`을 설정하고 재배포합니다. 자세한 절차는 `docs/oracle-vm-deployment.md`를 참고하세요.

## 프로젝트 구조 (요약)

- `frontend/src/app`: 라우트 엔트리
- `frontend/src/features`: 기능별 UI/도메인 모듈
- `frontend/src/features/community`: 게시판/포럼 페이지, 컴포넌트, 체스 보드 유틸
- `frontend/src/shared`: 기능에 종속되지 않는 공통 컴포넌트/훅/유틸
- `backend/app/api/routes`: API 라우트
- `backend/app/features`: 백엔드 기능 모듈과 도메인 서비스
- `backend/app/features/profile/services`: 프로필/가입/탈퇴 처리 로직
- `backend/app/features/community/domain`: 커뮤니티 체스/보드 검증 도메인 유틸
- `backend/app/shared`: 기능에 종속되지 않는 공통 백엔드 유틸/외부 서비스
- `docs`: 운영/분석/보안 문서

## 라우트 호환성 정책

리팩토링 중에도 기존 링크 호환성을 유지합니다.

- 공개 프로필 canonical 경로: `/user/[userId]`
- 별칭 경로 유지: `/profile/[userId]`
- 게시글 상세는 board/forum 별칭을 모두 허용

## 보안 관련 환경 변수

보호 계정(관리자 강제 role/display name) 정책은 환경 변수로 제어합니다.

- `FORUM_PROTECTED_ADMIN_EMAIL`
- `FORUM_PROTECTED_ADMIN_DISPLAY_NAME`

운영 환경에서는 기본값을 그대로 사용하지 말고 반드시 실제 운영 값으로 설정하세요.

## 테스트

백엔드 핵심 회귀(호환/보안) 테스트:

```bash
PYTHONPATH=$PWD/backend /opt/homebrew/bin/python3.11 -m pytest \
	backend/tests/test_profile_pagination.py \
	backend/tests/test_security_and_guards.py \
	backend/tests/test_forum_protected_admin_content.py \
	backend/tests/test_forum_signup_security.py \
	backend/tests/test_route_compatibility.py
```

프론트 정적 검사:

```bash
cd frontend && npm run lint
```

## 가드레일

- import 경계 규칙(`no-restricted-imports`) 적용:
	- `features`/`shared` -> `@/app/*` 직접 import 금지
	- 커뮤니티 도메인 컴포넌트/유틸은 `@/features/community/*` 경유 사용
	- `@/lib/*`, `@/types` 하위 호환 배럴 대신 실제 소유 모듈에서 직접 import
- 규칙 위치: `frontend/eslint.config.mjs`

## 참고 문서

- `docs/analysis-scheduling-and-logic.md`
- `docs/oracle-vm-deployment.md`
- `docs/forum-setup-checklist.md`
- `docs/security-production-checklist.md`
