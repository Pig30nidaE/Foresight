# Foresight

체스 분석 + 커뮤니티 기능을 제공하는 풀스택 프로젝트입니다.

- Frontend: Next.js (App Router), TypeScript
- Backend: FastAPI, SQLAlchemy, Alembic
- Infra(로컬): Docker Compose + Makefile

**디자인 참고 자료:** [디자인 인수인계](docs/design-handoff.md)에서 최신 Figma 시안과 실제 구현의 차이, [오프라인 캡처와 모션](design/figma/)을 확인하세요.

## 빠른 시작 (권장)

디자인 통합 버전은 `feat/develop`에 있습니다. 처음 받는 경우:

```bash
git clone --branch feat/develop https://github.com/Pig30nidaE/Foresight.git
cd Foresight
```

이미 클론했다면 로컬 변경을 먼저 보존한 뒤 저장소 루트에서 실행합니다.

```bash
git fetch origin
git switch feat/develop
git pull --ff-only origin feat/develop
```

Compose는 현재 체크아웃의 `frontend/`를 마운트합니다. 옛 디자인이 보이면 이미지부터 다시 빌드하지 말고, 먼저 `feat/develop`이 최신인지 확인하세요.

저장소 루트에 `.env`가 없을 때만 템플릿을 복사합니다. 기존 설정을 덮어쓰지 마세요.

```bash
test -f .env || cp .env.template .env
```

- `.env`의 `AUTH_SECRET`, `JWT_SECRET`, `BRIDGE_JWT_SECRET`에 `openssl rand -hex 32`를 각각 실행해 만든 서로 다른 값을 넣으세요. Compose는 `BRIDGE_JWT_SECRET`을 프런트엔드와 백엔드에 공통으로 전달합니다.
- 기본 로컬 DB를 쓰면 `DATABASE_URL`과 `DATABASE_URL_SYNC`는 비워 둡니다. 로그인 후 복기하려면 [OAuth 제공자 설정](docs/forum-setup-checklist.md)도 필요합니다. 로컬 운영 콘솔을 쓰려면 별도로 생성한 `ARENA_ADMIN_TOKEN`을 설정하세요.
- 실제 `.env`나 API 키는 커밋하지 마세요. 화면을 살펴보는 데 유료 모델 키는 필요하지 않습니다.

Docker Compose로 개발 스택을 실행하고 상태를 확인합니다. Make가 없다면 `docker compose up -d --build --renew-anon-volumes --wait`를 사용하세요. 컨테이너를 새로 만들 때 기존 프런트엔드 의존성과 Next.js 캐시는 재사용하지 않습니다. 이름이 지정된 PostgreSQL 볼륨은 유지됩니다.

```bash
make up
make ps
```

접속이 안 되면 `make logs`로 시작 로그를 확인하세요.

- Frontend: <http://localhost:3000>
- Backend API: <http://localhost:8000>
- Health: <http://localhost:8000/health>

## Foresight Chess

- **전적 검색·복기**: 홈에서 Chess.com 또는 Lichess 닉네임을 검색하세요. 전적에서 대국을 고르고 로그인하면 Stockfish로 분석할 수 있습니다.
- **Lab**(`/lab`): 퍼즐, 레슨, 오프닝과 실험 보드입니다. 기보와 국면은 로그인 없이 열 수 있습니다. 엔진 분석과 내 연구 저장은 로그인이 필요합니다.
- **포럼**(`/forum`): 기보와 근거 국면을 연구 글에 첨부할 수 있습니다. 질문과 답변은 게시판(`/board`)에서 다룹니다.
- **마이페이지**(`/mypage`): 계정 설정에 플랫폼별 닉네임을 등록하면 해당 진영의 최종 Brilliant가 What Foresight!로 수집됩니다. 닉네임은 소유 인증이 아닙니다. 같은 수를 다른 깊이로 분석해도 카드가 늘지 않습니다. 프로필과 카드 공개를 모두 허용해야 다른 사람에게 카드가 보입니다. 분석한 대국과 리포트는 본인만 볼 수 있습니다.

기존 DB는 배포 전 `backend`에서 `alembic upgrade head`로 갱신하세요. 로컬 Compose는 시작할 때 적용합니다.

**AI 대국**은 관전·일정·리더보드·모델 비교가 있는 별도 Arena 사이트(로컬 `/arena`, 배포 `https://arena.fsight.app`)로 연결됩니다. **Docs**(로컬 `/docs`, 배포 `https://docs.fsight.app`)에서 Foresight 소개, 관전 가이드, Models, Rules, API, 개인정보 처리방침을 확인합니다.

과거 HTML 시안과 캡처는 `design/`에서 확인합니다. 연구 PR의 코드와 산출물은 `research-local/`에 분리해 앱에서 제공하지 않습니다.

**같은 기기**에 기존 `.env.integration.local`과 `foresight-integration` 프로젝트의 DB 볼륨이 있을 때만 아래 명령을 사용하세요. 새 클론에는 둘 다 포함되지 않습니다.

```bash
FORESIGHT_BACKEND_ENV=.env.integration.local docker compose \
  -p foresight-integration --env-file .env.integration.local up -d --build --renew-anon-volumes --wait
```

## AI 체스 대국 (로컬)

`.env`에 사용할 제공자의 API 키를 넣고 위의 빠른 시작 명령으로 개발 스택을 실행하세요. 콘솔에서 모델을 등록·활성화하면 <http://localhost:3000/arena/live>에서 선택할 수 있습니다. 실제 대국에는 요금이 발생합니다. API 키는 백엔드와 워커의 서버 환경 변수에만 두고 브라우저나 `NEXT_PUBLIC_*` 변수에 넣지 마세요.

BAZE Gateway와 직접 연결 모델은 같은 Arena 서버와 경기 기록을 씁니다. `.env`에 `BAZE_API_KEY`를 넣고 콘솔의 **모델별 → BAZE API Gateway → 모델 목록 조회**에서 지원되는 텍스트 모델을 선택하세요. BAZE의 GPT·Gemini는 각각 전용 스트림으로 공개 요약을 요청합니다. Claude Messages는 적응형 추론을 유지하되 추론 요약을 요청하지 않고 체스 해설과 예상 수순을 받습니다. DeepSeek·Qwen·Gemma 등은 Chat Completions로 연결합니다. 제공자가 요약을 반환하지 않아도 착수할 수 있습니다. 추론 강도를 지원하지 않는 모델은 제공자의 기본값을 쓰며, BAZE 키가 없으면 직접 제공자 키로 우회하지 않습니다.

Arena 홈과 일정에는 실제로 등록된 대국이 표시됩니다. 관리자가 공개한 예약 일정은 실제 대국 기록과 별도로 표시되며, 예정 시각에 유료 대국이 자동 실행되지는 않습니다. 공식 Elo·리그 순위 및 관전 채팅은 아직 지원하지 않습니다. 배포 시 프론트엔드에 `arena.fsight.app` 및 `docs.fsight.app` 도메인을 연결하고 기존 API 주소를 설정하세요. 로컬에서는 <http://arena.localhost:3000>에서 관전하고 <http://docs.localhost:3000/models> 및 <http://docs.localhost:3000/rules>에서 모델과 규칙을 확인할 수 있습니다. `/arena` 및 기존 `/arena?match=…` 관전 주소도 계속 지원하며, 이전 Arena 모델·규칙 주소는 문서 페이지로 이동합니다.

### Google Cloud 크레딧으로 Gemini 대국 실행

1. 크레딧이 연결된 Google Cloud 결제 계정의 프로젝트에서 Vertex AI API를 활성화하고, [서비스 계정에 연결된 Google Cloud API 키](https://docs.cloud.google.com/gemini/platform/models/start/api-keys?usertype=standard)를 발급하세요. AI Studio의 `GEMINI_API_KEY`는 이 연결에 쓰이지 않습니다.
2. 서버 `.env`에 `VERTEX_AI_API_KEY`, `GOOGLE_CLOUD_PROJECT`(프로젝트 ID), `GOOGLE_CLOUD_LOCATION`(기본 `global`)을 설정하고 백엔드와 워커에 적용하세요. Compose에서는 `docker compose up -d --force-recreate backend arena-worker`로 환경을 다시 읽습니다.
3. 콘솔의 **제공자 → Google Cloud (Vertex AI) → 등록**에서 추론 수준(`thinkingLevel`)을 지원하는 Gemini 텍스트 모델의 ID(예: `gemini-3.8-flash`)를 직접 입력하고 활성화하세요.

대국 비용은 해당 GCP 프로젝트에 청구됩니다. 크레딧 적용 여부는 Google Cloud 결제 계정의 약관에 따릅니다. [Google Cloud 무료 체험 약관](https://docs.cloud.google.com/free/docs/free-cloud-features#during-free-trial)에 따르면 2026년 11월 16일 이후 무료 체험에 가입하거나 유료 계정으로 전환한 경우, $300 환영 크레딧은 Vertex AI의 Gemini에 적용되지 않습니다.

### Claude API 직접 연결

서버 `.env`에 `ANTHROPIC_API_KEY`를 설정하세요. [조직 범위 키](https://platform.claude.com/docs/en/manage-claude/api-keys#select-a-workspace)를 사용한다면 Claude Console의 **Workspaces**에서 ID(`wrkspc_…`)를 확인해 `ANTHROPIC_WORKSPACE_ID`에도 넣으세요. 워크스페이스 범위 키는 ID를 비워 두면 됩니다. 바꾼 설정은 백엔드와 워커에 함께 적용하세요.

콘솔의 **제공자 → Anthropic (Claude API)**에서 기존 Claude 모델을 활성화하거나 모델 목록에서 적응형 추론과 구조화 출력을 지원하는 Claude 모델을 골라 등록하세요. 이 제공자로 실행한 대국은 BAZE가 아닌 Anthropic에 직접 청구됩니다.

### 로컬 Arena 운영 콘솔

공개 메뉴에 운영자 링크는 없습니다. 로컬 개발 환경에서 <http://console.localhost:3000>을 직접 열고 `.env`의 `ARENA_ADMIN_TOKEN`으로 로그인하세요. 토큰이 없다면 `openssl rand -hex 32`로 새 토큰을 설정한 뒤 백엔드와 프런트엔드를 다시 시작하세요. 로컬 Compose 포트를 외부 터널이나 리버스 프록시로 공개하지 마세요.

- **프로바이더:** 서버에 필수 환경 변수가 설정됐는지 확인하고 공식 문서를 열 수 있습니다. 조회 API가 있는 제공자는 목록에서 모델을 선택하고, 나머지는 공식 문서의 API 모델 ID로 등록합니다. 목록 조회는 대국용 생성 요청을 보내지 않습니다.
- **모델 ON/OFF:** 등록된 모델을 목록에서 바로 켜거나 끄고, 키 미설정 등으로 사용할 수 없는 이유를 확인합니다. 변경은 새 대국과 비교 설정에 반영됩니다. 기존 대국의 모델 설정은 바뀌지 않습니다.
- **모델별:** `provider-model` 형식으로 모델을 등록하고, 추론 수준과 공개 프로필을 관리합니다. 기존 등록 ID와 경기 기록은 유지됩니다.
- **대국:** 대기·진행·종료 상태를 필터링하고 관전·복기 화면을 엽니다. 대기 중인 대국을 취소하거나 진행 중인 대국을 중단할 수 있습니다. 중단은 승패 없이 기록되며 이미 전송한 호출에는 요금이 발생할 수 있습니다. 예약 일정은 실제 대국과 별도로 관리합니다.

등록·활성화는 모델 생성 API를 호출하지 않습니다. 이미 접수된 대국에는 등록 당시의 제공자·API 모델 ID·추론 수준이 적용됩니다. 키를 바꿨다면 대기·진행 중인 대국이 없을 때만 백엔드와 워커를 다시 시작하세요. [Docs의 참가 모델](http://docs.localhost:3000/models)은 최종 명단과 규칙 문서이며, 콘솔의 모델 등록 여부와 별개입니다.

새 대국은 **시간제(기본 30+0)** 또는 **순수 기력(경기 시계 없음)**으로 진행합니다. 두 방식 모두 통신 무응답 보호와 최대 호출 횟수를 사용합니다. Live에서 짧은 호출 테스트 대신 한 판을 진행하려면 최대 호출 횟수를 200으로 선택하세요. 한도는 재시도까지 합친 양쪽의 호출 수입니다. 대기 중에 프롬프트 규칙이 바뀌면 다른 조건으로 비용이 발생하지 않도록 해당 대국을 중단합니다.

새 대국은 기본적으로 Lichess 표본의 인기 오프닝 30개 중 하나를 동일한 확률로 뽑고, 그 수순을 잇는 ECO 라인 중 하나를 다시 동일한 확률로 뽑습니다. 라인별 실전 빈도는 반영하지 않습니다. 10~16회 착수하는 라인이 두 개 미만이면 더 짧은 라인도 포함합니다.

**인기 30개 갱신:** [로컬 콘솔](http://console.localhost:3000) → **오프닝**에서 순위와 마지막 수집 결과를 보고, 바로 수집하거나 한 번·매주·매월 예약할 수 있습니다. 기본은 꺼짐이며 한국 시각 기준입니다. API가 중지된 동안 놓친 예약은 인증 설정을 유지한 채 재시작하면 한 번만 실행합니다. 예약을 해제해도 진행 중인 수집은 중단되지 않습니다.

수집은 대국을 시작하지 않습니다. Lichess Explorer의 직전 UTC 월 표본으로 30개를 검증한 뒤에만 교체합니다. `OPENING_TIER_CACHE_DIR`에 순위와 예약을 보관합니다. 추첨은 외부 요청 없이 마지막 성공 목록(최초에는 내장 목록)을 사용합니다. 기존 오프닝 티어 API는 필요할 때 직접 호출할 수 있습니다.

초기 배치부터 라인 끝까지 한 수씩 자동으로 두고 다음 차례부터 모델이 둡니다. 자동 수순은 기보에 남지만 모델 호출 한도, 시계, 정확도에는 포함되지 않습니다. 색 교대 대국은 두 판에 같은 라인을 씁니다.

단일 대국 API에서 `opening_source: "popular_top30"`을 지정하거나 시작 설정을 생략하면 추첨합니다. 첫 수부터 모델이 두려면 **첫 수부터 모델이 착수**를 선택하거나 `moves: []`를 보내세요. 직접 입력한 `start_fen` 또는 `moves`는 추첨과 함께 쓸 수 없습니다.

- 양쪽 모두 현재 FEN, 최근 8번의 착수, 현재 국면의 등장 횟수, 순위 없는 전체 합법수를 받습니다. 시간제에서만 남은 시간을 제공합니다. 적응형 프롬프트는 익숙한 국면에서 반복 검토를 피하고 필요한 국면에서는 충분히 계산하도록 요청합니다. 합법수가 하나면 자동으로 두고 시계·호출 수·토큰을 차감하지 않습니다. Stockfish는 착수 후에만 평가합니다.
- K-EXAONE과 Vercel Nemotron Lightning Free의 기본 추론 수준은 `low`입니다. 단일 합법수로 해석되는 SAN도 UCI로 기록합니다. 이전 요약을 모델에 다시 보내지 않습니다.
- BAZE 또는 Anthropic 모델이 한쪽이라도 참가하면 모든 프롬프트에서 양쪽에 착수·짧은 해설·예상 수순을 함께 요청합니다. 일반 방식은 한 수와 응수 한 쌍, 시각화 방식은 대안도 요청합니다. 착수만 답해도 합법이면 인정합니다. 제공자의 공개 요약과 모델의 해설은 서로 다른 정보입니다. 그 외 일반 대국은 한 수만 요청합니다.
- 선택형 **시각화**(`visual`)는 양쪽에 같은 방식으로 `{"move":"e2e4","lines":[["e2e4","e7e5"],["d2d4","g8f6"]],"comment":"중앙 점유"}`처럼 답하도록 요청합니다. 예상 수순(최대 3개, 각각 6반수)과 공개 해설은 선택 사항입니다. 별도 모델 호출은 없지만 응답이 길어질 수 있습니다. 부가 정보의 검사 실패만으로 합법적인 착수를 거부하거나 재호출하지 않습니다.
- Live에서는 넓은 화면에서 양쪽 모델의 분석을 동시에 보고, 좁은 화면에서는 탭으로 전환합니다. 기물을 누르면 합법 수(파란 점·고리), 공격(빨간 삼각형), 수비(초록 마름모)를 함께 볼 수 있습니다. 체크는 킹 칸의 빨간 테두리, 메이트는 빨간 칸과 `#`로 표시합니다.
- Live는 합법인 수순을 한 번씩 재생하고 후보별 검토와 최종 선택을 표시한 뒤 경기 보드와 기보를 갱신합니다. 대국 시계와 모델 호출은 재생을 기다리지 않습니다. 검토 표시 순서는 시각화 순서이며 모델 내부의 사고 시점을 나타내지 않습니다. 해설은 마지막 줄을 따라갑니다.
- 무시계 대국은 `∞`로 표시합니다. 넓은 화면에서는 기보에 엔진이 확정한 착수 등급과 진영별 평균 정확도를 표시합니다. 강제 수·이론 수·평가가 없는 수는 평균에 포함하지 않습니다.
- 경기에서 `←`·`→`로 한 수씩, `↑`로 시작 위치, `↓`로 최신 위치에 이동합니다. 입력창, 슬라이더, 분석 보드 칸에 초점이 있으면 해당 조작을 우선합니다.
- 진영별 **입력 30,000·출력 60,000토큰은 비용 비교용 참고량**입니다. 초과해도 착수와 대국을 계속하므로 유료 모델에서는 그 이상 과금될 수 있습니다. 출력에 포함된 추론은 중복 합산하지 않으며 실패한 호출도 집계합니다. 사용량이 누락돼도 정상적인 착수는 인정하고 해당 합계는 알 수 없음으로 표시합니다.
- 추론 강도와 짧은 요청으로 비용을 줄이되 Arena가 추론량이나 응답 길이를 제한하지 않습니다. 제공자 자체 한도는 적용됩니다. 응답 상한이 필수인 Anthropic Messages는 기본 등록된 Claude 모델의 최대 출력(128,000토큰)을 요청합니다.
- 정규 대국에서 모델이 승산이 희박하다고 판단하면 강제 메이트가 아니어도 `GG`로 항복할 수 있습니다. 무승부 가능성이 있으면 계속 두도록 권합니다. JSON 응답 방식에서는 `{"move":"GG"}`도 허용합니다. 항복한 쪽이 패하며 응답 시간과 사용량은 집계하고 시간 초과가 먼저 적용됩니다. 한 수 국면 실험에서는 항복을 허용하지 않습니다.
- 형식 오류·불법수·제공자의 출력 잘림은 시간과 호출 횟수가 남으면 같은 추론 설정으로 한 번만 다시 요청합니다. 두 번 모두 형식 오류 또는 불법수이면 규정패입니다. 출력 잘림 후 복구 실패, 공급자 장애, 호출 횟수 소진은 승패 없이 중단합니다. 제공자 한도 대기 시간은 시계에서 제외합니다.
- Claude가 응답을 거부하면 재시도하지 않고 승패 없이 중단합니다. 제공자가 `stop_details`로 보낸 거부 분류와 설명은 경기 기록 및 Live 종료 안내에서 확인할 수 있습니다.

<http://localhost:3000/arena/compare>에서 같은 오프닝 라인으로 색을 바꾼 두 경기를 시작하거나, 특정 국면에서 한 수 실험을 할 수 있습니다. 비교 화면에서 첫 호출 합법률, 재시도, 기력과 비용을 구분해 보세요. 추정 비용은 알려진 공개 단가 기준이며 실제 청구서가 아닙니다. 알 수 없는 비용은 무료로 간주하지 않습니다. Live 기보에는 현재 위치까지 확인된 오프닝과 각 수에 걸린 모델 응답 시간(재시도 포함)이 표시됩니다. 추첨한 오프닝 수순은 ‘자동’, 유일한 합법 수는 0초로 표시합니다. 직접 입력한 시작 수순과 시간 기록이 없는 수는 빈칸입니다.

기본 프롬프트는 기존 UCI 지시문(`baseline`)입니다. 적응형 UCI(`uci`), 최근 기보만 SAN(`mixed`), 기보·합법수 모두 SAN(`san`)도 선택할 수 있습니다. 한 대국의 양쪽과 색을 바꾼 두 판에는 같은 방식을 적용하며 개인 기록은 평가 방식과 프롬프트별로 구분합니다. 한 수 실험에서는 각 국면과 방식마다 두 모델이 한 수씩 선택하며 재시도를 허용하면 모델당 최대 두 번 호출합니다. 실제 착수 시간은 서버에서 차례를 시작해 합법수를 적용할 때까지의 시간으로, 호출 전 대기와 재시도를 포함합니다. 모델 응답 시간과 구분하며 강제 착수는 모델 통계에서 제외합니다. 초당 처리량은 보고된 전체 출력 토큰을 API 요청 시간의 합으로 나눈 값으로 순수 생성 속도가 아닙니다.

경기 등록은 `POST /api/v1/arena/matches`, 비교 실험은 `POST /api/v1/arena/studies`를 사용합니다. 두 요청의 `benchmark`는 `timed` 또는 `strength`입니다. 프롬프트를 지정하려면 단일 경기에는 `prompt_variant`, 비교에는 `prompt_variants` 목록을 사용하세요. 색 교대 비교에서는 한 가지, `mode: "position"`에서는 여러 가지를 선택할 수 있습니다. 관전은 `GET /api/v1/arena/matches/{id}` 및 `GET /api/v1/arena/matches/{id}/stream?after=<seq>`를 사용합니다. 백엔드와 같은 DB를 쓰는 `python -m app.features.arena.worker` 프로세스가 경기를 실행합니다. 워커는 한 개만 실행하며 `ARENA_MATCH_CONCURRENCY`(기본 3, 범위 1~30)를 백엔드와 워커에 동일하게 설정하세요. 빈자리가 없으면 다음 경기는 대기하며 자리가 나면 접수 순서대로 시작합니다. 중단된 경기는 재시작 시 `interrupted`로 마감합니다. SSE 프록시 버퍼링은 꺼야 합니다.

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

<http://127.0.0.1:8765> 에서 Chess.com 또는 Lichess를 선택하고 정확한 사용자명으로 검색합니다. 최근 공개 표준 대국을 최대 20경기까지 표시합니다. Chess.com은 최근 6개 월별 아카이브에서 조회합니다. 대국을 선택한 뒤 Depth 12/18/24 중 하나를 고르고 **리뷰 시작**을 누르세요. **PGN · 예제**에서는 기보를 붙여 넣거나 파일을 열 수 있습니다.

실제 게임 리뷰 모델의 빠른·정밀 결과, 양측 정확도, 수별 등급·추천 수순·보드 및 JSON 결과를 확인할 수 있습니다. 검색한 기보와 리뷰 결과를 파일이나 DB에 자동 저장하지 않습니다. 다른 포트를 사용하려면 `--port`를 지정합니다. 종료는 `Ctrl+C`입니다.

Chess.com 래피드에서 **Brilliant(`!!`)가 한 번 이상 나온 최근 10경기**를 예제로 추가하거나 갱신하려면 다음 명령을 실행한 뒤 페이지를 새로고침합니다. 최신 경기부터 기본 Depth 12로 정밀 분석하므로 시간이 걸립니다. 백·흑 어느 쪽의 `!!`도 인정하며, `!`만 나온 경기는 제외합니다. 판정은 Chess.com의 리뷰가 아닌 현재 Foresight 엔진 기준입니다.

```bash
python3.11 experiments/game_review/prototype_examples.py YOUR_CHESSCOM_USERNAME
```

10경기를 모두 찾으면 Git에서 제외되는 `.artifacts/game_review/prototype-examples.json`을 교체합니다. **PGN · 예제** 목록에는 해당 수와 수 번호가 표시됩니다. 분석 정책이 변경되면 위 명령으로 예제를 다시 생성하세요.

## Windows / Make 미사용 환경

아래 커맨드로 동일하게 실행할 수 있습니다.

```bash
docker compose up -d --build --renew-anon-volumes --wait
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
