# Refactoring Notes

이 문서는 현재 코드 구조의 유지보수 기준을 요약합니다. 기존 URL/API 호환성은 유지하되, 구현 소유권은 기능 모듈로 모읍니다.

## Frontend

- `frontend/src/app`: Next.js App Router 엔트리. 가능하면 페이지 wrapper만 둡니다.
- `frontend/src/features/community`: 게시판/포럼 페이지, 컴포넌트, 체스 보드 편집/표시 유틸.
- `frontend/src/features/dashboard`: 대시보드 API, 타입, 차트/분석 컴포넌트.
- `frontend/src/features/opening-tier`: 오프닝 티어 API, 타입, 카탈로그, 화면 컴포넌트.
- `frontend/src/features/user-profile`: 마이페이지/공개 프로필 API, 타입, 페이지 컴포넌트.
- `frontend/src/shared`: 기능에 종속되지 않는 공통 UI, hooks, API client, i18n, 타입.
- `frontend/src/auth`: Auth.js 설정과 backend bridge JWT 발급 유틸.

## Backend

- `backend/app/api/routes`: FastAPI 라우트. 인증/요청 파라미터/응답 모델 연결만 담당합니다.
- `backend/app/features/profile/services`: 프로필, 가입, 탈퇴, 저장된 분석 게임 처리 로직.
- `backend/app/features/community/services`: 게시글, 댓글, 좋아요, 신고, moderation 로직.
- `backend/app/features/community/domain`: 커뮤니티 체스/보드 annotation/이미지 인식 도메인 유틸.
- `backend/app/features/dashboard/services`: 전적/전술 분석 서비스.
- `backend/app/features/opening_tier`: 오프닝 티어 카탈로그와 캐시 갱신 서비스.
- `backend/app/shared`: 공통 인증 보조, 이미지 저장/검증, 외부 API client, signup helper.

## Guardrails

- 프론트 `features`/`shared` 레이어에서 `@/app/*` 직접 import 금지.
- 커뮤니티 도메인 코드는 `@/features/community/*` 아래에서 소유.
- `@/lib/*`, `@/types` 같은 하위 호환 배럴은 제거하고 실제 소유 모듈에서 직접 import.
- 레거시 route alias는 테스트로 유지합니다: `/profile/[userId]`, `/board/[postId]`, `/forum/[postId]`, `/api/v1/forum/*`.

## Verification

```bash
PYTHONPATH=$PWD/backend python -m pytest backend/tests
cd frontend && npm run lint && npm run build
```
