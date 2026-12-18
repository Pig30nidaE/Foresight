# Foresight 디자인·개발 인수인계

최신 시안은 [Figma Chess](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=88-164)에서 확인한다. 저장소의 [선택 수 캡처](../design/figma/chess-review.png)와 [깃털펜 영상](../design/figma/what-foresight.mp4)은 이전 버전이다.

## 다른 로컬에서 시작하기

새 클론과 기존 체크아웃 업데이트는 [README 빠른 시작](../README.md#빠른-시작-권장)을 따른다.

- **디자인만 확인:** [캡처와 MP4](../design/figma/)는 로그인 없이 열린다. 편집은 [Figma 원본](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight)에서 한다. [MCP 설정](../.mcp.json)은 연결 주소만 담고 있다. 새 기기에서는 Figma 인증과 파일 권한이 별도로 필요하다.
- **앱 실행:** Docker Compose가 PostgreSQL 16을 준비하고 백엔드에서 `alembic upgrade head`를 실행한다. 백엔드가 정상 상태가 되면 프런트엔드와 `arena-worker`가 시작된다. 첫 빌드에서 Stockfish 18을 컴파일한다.
- **이전 기기와 다른 부분:** `.env`, `.env.integration.local`, Docker DB 볼륨, 브라우저의 복기 캐시, 업로드 파일, `research-local/`, `.artifacts`는 Git으로 옮겨지지 않는다. 새 DB에서는 기존 대국·일정·직접 추가한 모델이 보이지 않는 것이 정상이다. 동일한 Compose 프로젝트 이름을 써도 다른 기기의 볼륨과 동기화되지 않는다. 이전 기록이 필요하면 별도 보안 경로로 DB를 이관하고, 대기 대국을 확인하기 전에는 워커를 시작하지 않는다.

## 어떤 자료를 기준으로 볼까

| 자료 | 용도와 적용 범위 |
|---|---|
| [Foresight Chess](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=88-164) | 전적 검색 중심 홈, 게임 분석, Lab, Community의 최신 **설계**. `참고 / 초기 시안`보다 번호가 붙은 본편과 상태별 프레임을 우선한다. |
| [Foresight Arena](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=0-1) | 어두운 관전 테마와 화면 위계의 기준. 실제 Live는 시안 이후 양쪽 분석판과 기보 배치가 바뀌었다. 동작은 앱과 회귀 테스트를 기준으로 한다. |
| [기존 HTML 시안](../design/foresight-chess/DESIGN.md) | 초기 에디토리얼 방향, 비교 근거, 35개 화면과 모바일 예시. 저장소에서 `design/foresight-chess/index.html`을 직접 열 수 있다. Next.js가 이 파일을 불러오는 것은 아니다. |
| [현재 앱](../frontend/src/app/) | `/`에서 플레이어를 검색한다. 예시 데이터가 있는 이전 시안은 앱 메뉴와 경로에서 제공하지 않는다. |

## 디자인 원칙

1. **한 화면에서 먼저 읽을 대상을 정한다.** Chess 홈은 플레이어 검색, 복기와 Live는 보드, 비교는 조건과 표본, 포럼은 글 제목과 근거 국면이 먼저다. 같은 크기의 카드로 모든 기능을 나열하지 않는다. 얇은 구분선과 여백으로 묶는다.
2. **국면이 선택 상태의 기준이다.** 선택한 반수에 보드, 이동한 두 칸, 평가, 기보 행, 상세 설명을 맞춘다. 실전과 가상 수순을 구별하고 원래 수로 돌아오는 동작을 제공한다. 보드와 조작부는 텍스트 길이나 결과 표시 때문에 밀리지 않아야 한다.
3. **표본과 출처를 숨기지 않는다.** 비교할 때 시간제·프롬프트·경기 수를 같이 보여 준다. 미평가 수, 미보고 토큰, 불명인 비용을 0으로 바꾸지 않는다. 시안의 전적·습관 진단·모델명은 예시이며 실측값이나 런타임 설정이 아니다.
4. **상태를 색 하나에 맡기지 않는다.** 등급명, 도형, 테두리, 선택 표시를 함께 쓴다. 숫자는 고정 폭으로 정렬하고, 작은 화면은 보드와 조작을 우선한다. 키보드 포커스를 보존하고 동작 줄이기 설정에서는 최종 상태를 바로 읽을 수 있게 한다.

### 색과 활자

| 용도 | [Chess 시안](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=90-355) | [Arena 시안](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=90-197) |
|---|---|---|
| 페이지 / 패널 / 구분선 | `#FDF9F1` / `#FFFFFF` / `#DBC1BC` | `#0A0E17` / `#181B25` / `#434655` |
| 본문 / 보조 / 강조 | `#1C1C17` / `#55423F` / `#6D2417` | `#DFE2EF` / `#C3C6D7` / `#89CEFF` |
| 보드 밝은 칸 / 어두운 칸 | `#F7F3EB` / `#C49A6C` | `#E7DFCF` / `#859786` |
| 보조 표현 | 분석 지표 `#254235`, 주석 `#7A582F` | 기보 강조 `#F5BD77`, 분석판 `#D7D0BF` / `#718474` |

Figma에서 한글은 Noto Sans KR, 복기 숫자·영문은 Space Grotesk, 홈 손글씨는 Caveat, 복기 서명은 Dancing Script를 쓴다. [공통 내비게이션과 기물 12종](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=110-10221)은 Chess의 공통 컴포넌트다. 모델 로고는 글자와 배경을 뺀 심볼을 쓰고 밝은 면과 어두운 면에서 모두 확인한다.

[Chess 테마](../frontend/src/app/globals.css)는 `.chess-site` 안에서 적용한다. [Arena 테마](../frontend/src/app/arena/arena-site.module.css)는 별도 범위다.

## Chess 설계와 구현 경계

| 흐름 | 시안에서 정한 동작 | 현재 구현·수정 지점 |
|---|---|---|
| [홈](../design/figma/chess-home.png) → [전적](../design/figma/chess-records.png) | Chess.com·Lichess 닉네임 검색 → 전적 → 대국 선택 | [홈](../frontend/src/features/home/)과 `/game-analysis`에서 [공통 검색 폼](../frontend/src/features/dashboard/PlayerSearch.tsx)을 사용한다. |
| 로그인 · [데스크톱](../design/figma/chess-login.png) / [모바일](../design/figma/chess-login-mobile.png) | [Figma의 로그인 화면](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=140-17198)은 공통 메뉴의 Login에서 열고, 홈으로 돌아갈 수 있다. | [`/auth/signin`](../frontend/src/app/auth/signin/page.tsx)에서 Google·Discord·Lichess 계정을 선택한다. [OAuth 설정](forum-setup-checklist.md)이 없는 버튼은 비활성화된다. Compose는 루트 `.env`, 프런트엔드 단독 실행은 `frontend/.env.local`에 설정한다. |
| [요약](../design/figma/chess-summary.png) ↔ [기보](../design/figma/chess-review.png) | 보드는 그대로 두고 오른쪽만 전환한다. | [복기 패널](../frontend/src/features/dashboard/components/GameAnalysisPanel.tsx)에서 양쪽 정확도·등급 분포·평가 흐름과 선택 수를 본다. |
| [최선 수순](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=120-21080) | 예: 실전 `5...Bxd1`에서 대안 `5...dxe5 6.Qxg4 Nf6`을 한 반수씩 따라가고 ‘실전으로’ 돌아온다. | 앱은 `fen_before`에서 `top_moves[].pv`를 재생한다. 복귀 시 선택 수의 `fen_after`를 쓴다. 표시 순서를 뒤집어도 실제 `halfmove`와 수순 순서는 유지한다. |
| [국면 공유](../design/figma/chess-share.png) | 선택 국면에서 실험 보드 또는 포럼 작성으로 이어진다. | `/lab/analysis`, `/forum` |
| [Lab](../frontend/src/features/lab/) | 퍼즐, 레슨, 오프닝과 실험 보드 | 국면 열기와 착수는 공개, 엔진 분석과 개인 연구 저장은 로그인 후 가능하다. |
| [마이페이지](../frontend/src/features/user-profile/) | 프로필 꾸미기와 What Foresight! 컬렉션 | 카드 공개는 프로필과 별도 동의가 필요하다. 분석 대국과 리포트는 본인만 본다. |

### 글·문서·운영 화면

- **[포럼](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=156-16344)** — `/forum`에서 제목, 글쓴이, 본문, 근거 국면 순으로 읽을 수 있게 한다. 소제목과 인용은 본문 안에서 구분하고, 수순과 도판이 문단을 가리지 않게 한다. 목록과 읽기 화면에 편집 도구를 늘어놓지 않는다.
- **[Docs](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=156-16345)** — [MediaWiki Vector](https://www.mediawiki.org/wiki/Skin:Vector/2022/Design_documentation)처럼 문서 이동과 글 안의 목차를 구분하고 [Stripe API](https://docs.stripe.com/api)처럼 요청과 예시를 붙여 둔다. `docs.localhost:3000`의 `/`, `/guide`, `/models`, `/rules`, `/api`, `/privacy`는 일반 로컬 주소에서 `/docs`를 앞에 붙이면 된다. `/api`는 문서, `/api/v1/`은 실제 요청 경로다.
- **[Console](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=156-16346)** — [GitHub Actions](https://docs.github.com/actions/managing-workflow-runs/viewing-workflow-run-history)의 실행 이력과 [Vercel](https://vercel.com/docs/deployments/managing-deployments)의 상태 필터를 참고했다. 상태는 목록에서 비교하고 상세 설정은 선택한 항목에서 다룬다. 운영자 화면은 공개 사이트와 프로토타입 메뉴에서 연결하지 않는다.

### 선택 수 강조: What foresight!

[실제 모션이 있는 프레임 `120:10700`](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=120-10700) · [모션 컴포넌트](https://www.figma.com/design/jh3hI1ErdCzGQM7uguMVTW/Foresight?node-id=116-10417) · [재생용 MP4](../design/figma/what-foresight.mp4)

- **위치:** 1280×992 시안에서 본문 폭은 1152px, 좌측은 평가 막대를 포함한 640px 영역과 600px 정사각 보드, 우측은 456px 패널이다. 문구는 오른쪽 **기보 탭의 선택 수 카드(456×148) 첫 줄**, 등급과 평가값 사이다. 페이지 제목이나 화면 하단에 따로 넣지 않는다.
- **조건:** 실전의 `brilliant` 수에만 서명을 표시한다. `great`, 요약과 가상 수순에서는 숨긴다. 공유 카드와 동작 줄이기에서는 완성된 글씨만 표시한다.
- **수집:** 연결한 플랫폼 닉네임이 둔 수인지 서버에서 확인한다. 최종 분석 전에는 카드가 저장되지 않는다.

## 실행 구조와 작업 이력

| 커밋 | 반영된 작업 | 이어서 볼 곳 |
|---|---|---|
| `44f34ab` | 무료 Stockfish 리뷰(#30), 보안 업데이트(#31), AI 대국(#33)과 Alembic 이력 통합. 개인 연구(#32)는 제외. | [게임 분석 API](../backend/app/api/routes/game_analysis.py), [판정 엔진](../backend/app/ml/game_analyzer.py), [마이그레이션](../backend/alembic/versions/) |
| `3656e24` | 이전 에디토리얼 홈·내비게이션 및 라이트/다크 테마 | [시안 보관본](../design/foresight-chess/) |
| `2516ce8` | Arena·Docs·운영 콘솔 분리, DB 모델 등록과 경기별 설정 보존, 공급자별 스트림 처리, 실시간 관전·후보 재생·비교, 디자인 자료 추가. | [Arena 화면](../frontend/src/app/arena/), [데이터·관리 클라이언트](../frontend/src/features/arena/), [대국 서비스](../backend/app/features/arena/) |

### 사이트와 API 경계

하나의 Next.js 앱에서 [호스트별 경로](../frontend/next.config.js)와 [요청 처리](../frontend/src/proxy.ts)를 분리한다. `localhost:3000`에서는 `/arena`와 `/docs`를 쓸 수 있다. `arena.localhost:3000/live`와 `docs.localhost:3000/models` 등 전용 호스트에서는 같은 출처의 `/api/v1`을 통해 백엔드에 연결한다. Compose 안의 `FORESIGHT_INTERNAL_API_URL`은 컨테이너용 주소이고 `FORESIGHT_API_URL`은 브라우저에서 닿는 주소다.

관리 기능은 개발 환경의 `console.localhost:3000`과 인증된 관리 경로만 사용한다. 일반 `/api/v1/arena/admin/*` 프록시는 차단한다. `ARENA_ADMIN_TOKEN`은 콘솔 로그인용이고 `ARENA_OPERATOR_TOKEN`은 서버 간 대국 생성용이다. 로컬 스택을 외부 터널이나 공개 프록시에 연결하지 않는다.

### 게임 리뷰

로그인 후 [분석 대기열](../frontend/src/features/dashboard/contexts/AnalysisQueueContext.tsx)이 플랫폼·대국 ID·깊이(12/18/24)로 작업을 구분한다. `POST /api/v1/game-analysis/game/stream`으로 PGN을 전송한다. 새 분석에서는 빠른 결과(`preview_complete`)를 먼저 보여 주고 정밀 결과(`complete`)로 대체한다. 서버 캐시는 최종 단계만 저장하므로 캐시 적중 시 미리보기를 기다리지 않는다.

### Arena Live

- **경기 실행:** `POST /api/v1/arena/matches` 또는 `/api/v1/arena/studies`로 접수한다. [워커](../backend/app/features/arena/worker.py) 한 프로세스가 같은 PostgreSQL에서 대기 경기를 가져온다. [대국 로직](../backend/app/features/arena/play.py)은 합법수를 검사하고 착수 후에만 Stockfish로 평가한다. 관전은 경기 조회와 `GET /api/v1/arena/matches/{id}/stream?after=<seq>`를 사용한다.
- **표시 순서:** [후보 재생](../frontend/src/app/arena/analysis-replay.mjs) → 후보별 원위치 복귀와 선택 표시 → [실제 착수·기보 갱신](../frontend/src/app/arena/presentation.mjs) → 두 분석판을 실전과 동기화한다. 화면의 재생만 기다리며 API 호출과 경기 시계는 계속 간다. 공개 요약·체스 해설·후보 표시 순서는 모델의 내부 사고 기록이 아니다.
- **배치:** [Figma 관전 시안](../design/figma/arena-live.png)은 분석 탭 하나를 둔 예시다. [현재 Live](../frontend/src/app/arena/ArenaLive.tsx)는 1280px 이상에서 백 분석 → 경기 보드 → 기보 → 흑 분석 순이며, 그 미만에서는 분석 탭을 쓴다. 570px 이하에서는 보드 → 분석 → 기보로 쌓는다. 진영 박스와 평가 그래프는 같은 흑백 방향을 쓴다. 무시계는 `∞`, 종료 후에는 `LIVE` 대신 결과를 표시한다.
- **운영 경계:** [Docs의 공개 명단](../frontend/src/features/arena/data/final-roster.ts)과 [실행 모델 레지스트리](../backend/app/features/arena/registry.py)는 별개다. [로컬 콘솔](http://console.localhost:3000)에서 모델을 활성화해도 기존 대국의 설정은 바뀌지 않는다. 예약 일정은 자동으로 대국을 시작하지 않는다. 개인 기록은 최근 최대 100경기 표본이며 공식 Elo·리그 순위와 관전 채팅은 미제공이다.
- **비용과 복구:** 실제 대국·비교는 과금될 수 있다. 제공자 키는 서버에만 둔다. 대기·진행 경기가 없는 상태에서만 키를 바꾸거나 워커를 재시작한다. 재시작 시 진행 중이던 경기는 중복 호출을 피하려고 `interrupted`로 마감한다. [대국 규칙과 제공자 설정](../README.md#ai-체스-대국-로컬)을 참고한다.

## 이어서 작업할 때 확인할 것

Figma에 접속할 수 없으면 [포럼 목록](../design/figma/chess-forum.png) → [원고 작성](../design/figma/chess-forum-compose.png) → [기보가 있는 본문](../design/figma/chess-forum-article.png), [Docs 첫 화면](../design/figma/arena-docs.png), [운영 개요](../design/figma/arena-console.png)를 참고한다. 시안의 대국과 일정은 예시다.

1. **기본 구동:** `docker compose ps`, `curl -fsS http://localhost:8000/health`로 서비스와 API를 확인한다. [홈](http://localhost:3000/), [복기 진입](http://localhost:3000/game-analysis), [Live](http://localhost:3000/arena/live), [모델 문서](http://docs.localhost:3000/models)를 연다. 키 없이 화면만 확인할 때는 대국을 만들 필요가 없다.
2. **복기 변경:** 요약 ↔ 기보, 선택 수 변경, 추천 수순 진입·복귀에서 보드와 선택 행이 일치하는지 본다. 서명 표시 조건과 정적 공유 카드, 동작 줄이기도 확인한다.
3. **관전 변경:** 연속 착수, 과거 수 탐색 후 최신 복귀, 무시계, 종료 상태를 확인한다. 1280px 양쪽과 모바일에서 보드·기보·분석판이 같은 실전 국면으로 돌아와야 한다.

프런트엔드는 Node 24에서 `frontend` 디렉터리의 `npm ci` 후 `npm run lint`, `npx tsc --noEmit`을 사용한다. 관전 재생 테스트는 `node --test src/app/arena/*.test.mjs`다. 백엔드는 Python 3.11에 [의존성](../backend/requirements.txt)과 pytest를 설치한 뒤 저장소 루트에서 변경 영역에 맞춰 실행한다.

```bash
PYTHONPATH=backend python -m pytest backend/tests/test_game_analysis_queue.py backend/tests/test_game_analysis_tiers.py backend/tests/test_review_engine.py
PYTHONPATH=backend python -m pytest backend/tests/test_arena_*.py
```

호스트에 Stockfish가 없으면 실제 엔진 테스트가, `ARENA_TEST_DATABASE_URL`이 없으면 PostgreSQL 통합 테스트가 일부 생략된다. 테스트 URL은 개발 기록이 있는 DB가 아니라 **폐기 가능한 별도 PostgreSQL**을 가리켜야 한다.
