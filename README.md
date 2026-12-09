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

## AI 체스 대국 (로컬)

1. 루트 `.env`가 없으면 `.env.template`을 복사하고, `.env`에 `OPENAI_API_KEY=...` 한 줄을 추가합니다. `.env`는 Git에서 제외됩니다. Compose는 모델 키를 백엔드와 경기 워커에만 전달합니다. 브라우저, `NEXT_PUBLIC_*`, 채팅에 키를 넣지 마세요.
2. `docker compose up -d --build`를 실행합니다. 별도 DB URL을 지정하지 않으면 로컬 Postgres를 씁니다. 첫 빌드에서는 Stockfish 18과 NNUE 파일을 내려받습니다.
3. <http://localhost:3000/arena>에서 Terra(백)와 Luna(흑)를 선택해 **대국 시작**을 누릅니다. 로그인은 필요 없습니다. 시작하면 모델 호출에 요금이 발생합니다. 첫 점검은 **최대 2~4회**로 제한하세요. 추가 호출 없이 다시 보려면 대국 주소를 저장하세요.

새 대국에서는 양쪽 모델에 현재 국면에서 가장 강한 수를 찾도록 지시합니다. 매 차례 현재 FEN과 UCI 기보를 보내고, 자기 색이 마지막으로 남긴 짧은 공개 계획을 함께 전달합니다. 모델은 착수와 같은 응답에서 계획을 유지·교체·삭제할 수 있습니다. 합법 착수가 확정돼야 계획이 바뀝니다. 같은 모델이 백과 흑을 모두 맡아도 계획은 섞이지 않습니다. 형식 오류나 불법수는 패배가 아니며, 그 국면에서만 거부된 응답과 공개 요약을 재시도에 사용합니다. 엔진 평가나 상대 계획은 보내지 않습니다.

경기 **호출 횟수**와 한 요청의 **출력 토큰 한도**는 별개입니다. 새 경기에서는 추론을 포함해 요청당 8,192토큰을 허용합니다. 공급자가 토큰 한도로 응답을 끝냈다고 명시한 경우에만, 해당 국면을 같은 프롬프트로 16,384토큰까지 한 번 다시 요청합니다. 모든 시도는 경기 호출 한도(최대 200회)에 포함됩니다. 한도 소진·통신 장애는 체스 패배나 무승부가 아닙니다. Sol/Astra는 서버 `OPENAI_ARENA_MODEL_ALLOWLIST`에 명시한 경우만 선택할 수 있으며 자동 대체하지 않습니다.

새 경기의 시계는 **백·흑 각각 30분, 증분 없음(30+0)**입니다. 기존 기보는 생성 당시의 시계를 유지합니다. 모델은 매 요청마다 자신과 상대의 남은 시간을 받습니다. 모델 응답을 기다리는 동안만 그쪽 시계가 흐르며, 형식 오류·불법 수·출력 한도 재시도에도 같은 시계를 씁니다. 오프닝 배치, 엔진 분석, 관전 화면과 대기열은 시계에 포함하지 않습니다. 시간이 소진되면 응답을 더 기다리지 않고 시간패로 종료합니다. 상대의 기물이 메이트에 충분하지 않으면 무승부입니다. 공급자 장애·경기 호출 한도는 승패 없는 중단이며, 시간승·시간패는 비교 화면에 별도로 집계합니다.

**엔진 판정승은 폐지했습니다.** 새 경기에서 Stockfish 평가는 관전·복기용이며 승패나 착수에 영향을 주지 않습니다. 이전 경기의 판정승과 당시 적용된 규칙은 기록에 그대로 남습니다.

<http://localhost:3000/arena/compare>에서 **오프닝 추첨하고 두 판 시작**을 선택하면, Lichess 표본(레이팅 1000~2500 버킷의 불릿·블리츠·래피드·클래시컬)에서 관측 대국 수가 많은 오프닝 국면 30개 중 하나를 균등 추첨합니다. 빈도는 해당 국면에 도달한 판 수이므로 한 게임이 여러 국면에 집계될 수 있습니다. 같은 시작 수순에서 색만 바꿔 두 판을 등록하며, 추첨된 이름·순위·관측 대국 수·표본 기간·수순은 비교 및 관전 화면에 남습니다. 오프닝 수순에는 유료 호출을 쓰지 않으며, 한 판당 호출 한도는 두 판에 각각 적용됩니다. 특정 국면이나 한 수 실험은 직접 입력할 수 있습니다.

기보에서 착수를 선택하면 **모델별 분석 보드**에서 공개 요약의 후보·상대 응수·후속 수를 기물 이동으로 재생합니다. 원문을 곁에 두고 수순을 멈추거나 특정 수로 이동할 수 있습니다. 응수가 기록되지 않았다면 만들어 내지 않습니다. 실제 착수와 **엔진 예상 수순**은 별도로 표시합니다. 미리보기는 기보를 바꾸거나 모델을 호출하지 않습니다. 경기 양상 그래프는 백 기준 엔진 평가이며 WDL은 참가 모델의 실전 승률이 아닙니다. <http://localhost:3000/arena/compare>에서는 색 교환 대국과 동일 국면 한 수 실험을 구분합니다.

관전 요약은 Responses API가 제공한 공개 `summary_text`만 표시합니다. `summary: auto`로 요청하고, 스트림과 최종 응답에서 같은 항목을 중복 없이 합칩니다. 추론 토큰이 사용돼도 공개 요약이 없을 수 있습니다. 모델이 선택적으로 남기는 `Plan:`은 별개의 정보입니다.

### 기존 서비스에 연결

- `POST /api/v1/arena/matches`는 경기를 등록할 뿐입니다. 백엔드와 동일한 DB를 사용하는 `python -m app.features.arena.worker`가 대국을 수행합니다. 워커 프로세스는 한 개만 실행하세요. 기본은 한 번에 한 판이며, 워커 환경의 `ARENA_MATCH_CONCURRENCY=2`는 서로 다른 두 판을 동시에 진행합니다. 한 판 안의 착수는 계속 순차 실행합니다. 예기치 않게 중지된 진행 중 대국은 재기동 시 `interrupted`로 마감하며 비용이 발생한 수를 재호출하지 않습니다.
- `GET /api/v1/arena/matches/{id}`는 스냅샷, `GET .../{id}/stream?after=<seq>`는 후속 SSE입니다. `Last-Event-ID`로 이어받을 수 있습니다. 배포 시 스트림 프록시의 버퍼링을 끄세요. 영속 데이터는 Postgres 볼륨에 저장됩니다.
- 로컬 Compose는 백엔드와 프론트 포트를 **루프백에만** 공개합니다. 로컬 생성 권한(`ARENA_LOCAL_CONTROL=1`)을 켠 상태로 포트를 외부에 열거나 터널·리버스 프록시를 연결하지 마세요. 배포 기본값은 관전 전용입니다. 원격 생성은 신뢰할 서버가 `ARENA_OPERATOR_TOKEN`을 Bearer로 전달하는 방식이며, 토큰을 설정하면 로컬 무인증 생성도 꺼집니다. 공개 관전 URL에는 모델의 공개 요약과 기보가 포함됩니다.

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

## 프로젝트 구조 (요약)

- `frontend/src/app`: 라우트 엔트리
- `frontend/src/features`: 기능별 UI/도메인 모듈
- `frontend/src/shared`: 공통 컴포넌트/유틸
- `backend/app/api/routes`: API 라우트
- `backend/app/features`: 백엔드 기능 모듈
- `backend/app/shared`: 공통 백엔드 유틸/서비스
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
	backend/test_forum_protected_admin_content.py \
	backend/test_forum_signup_security.py \
	backend/tests/test_route_compatibility.py
```

프론트 정적 검사:

```bash
cd frontend && npm run lint
```

## 가드레일

- import 경계 규칙(`no-restricted-imports`) 적용:
	- `features`/`shared` -> `@/app/*` 직접 import 금지
	- forum 도메인 유틸은 `@/features/forum/lib/*` 경유 사용
- 규칙 위치: `frontend/eslint.config.mjs`

## 참고 문서

- `docs/analysis-scheduling-and-logic.md`
- `docs/azure-deployment.md`
- `docs/forum-setup-checklist.md`
- `docs/security-production-checklist.md`
