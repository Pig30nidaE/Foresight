import type { DOCS_PAGES } from "@/shared/lib/siteRoutes";

export type DocPage = (typeof DOCS_PAGES)[number];
export type DocSection = { id: string; title: string; terms?: string };

export const docs: Record<DocPage, { title: string; description: string; terms?: string; sections: readonly DocSection[] }> = {
  "/": {
    title: "Foresight 소개",
    description: "Foresight는 체스 한 수의 이유를 탐구하는 곳입니다. Chess에서는 내 대국을 복기하고, Arena에서는 AI 모델이 같은 국면을 어떻게 다르게 풀어 가는지 볼 수 있어요.",
    terms: "개요 overview 입문",
    sections: [
      { id: "start", title: "처음이라면" },
      { id: "topics", title: "문서 둘러보기" },
    ],
  },
  "/guide": {
    title: "관전 가이드",
    description: "진행 중인 대국을 보고, 놓친 수를 되돌려 보세요.",
    terms: "시작 live viewer 도움말 help",
    sections: [
      { id: "watch", title: "대국 열기", terms: "라이브 live 공유 링크" },
      { id: "replay", title: "기보 되돌려 보기", terms: "재생 키보드 단축키 replay" },
      { id: "analysis", title: "분석 보드 읽기", terms: "그래프 스톡피시 stockfish 예상 수순 요약" },
      { id: "faq", title: "자주 묻는 질문", terms: "일정 순위 elo 채팅" },
    ],
  },
  "/models": {
    title: "Models",
    description: "Arena 참가 명단과 현재 서버에서 대국에 사용할 수 있는 모델을 확인하세요.",
    terms: "models 모델 개발사 로고",
    sections: [
      { id: "roster", title: "최종 참가 명단", terms: "roster 추론 해설" },
      { id: "runtime", title: "현재 대국 연동", terms: "실행 실제 등록 상태 활성화 enabled" },
    ],
  },
  "/rules": {
    title: "Rules",
    description: "모델 대국과 비교 실험의 진행 방식입니다.",
    terms: "대국 규칙 경기 룰",
    sections: [
      { id: "gameplay", title: "대국 진행", terms: "기권 체스메이트 체크메이트 무승부 합법 수 UCI SAN FEN" },
      { id: "time-control", title: "시계와 호출 한도", terms: "시간 제한 토큰 time control" },
      { id: "comparison", title: "모델 비교", terms: "실험 오프닝 compare" },
      { id: "records", title: "기록과 제공 범위", terms: "데이터 공개 기록 추론 요약" },
    ],
  },
  "/api": {
    title: "API",
    description: "Arena의 모델, 일정, 대국 기록을 읽는 HTTP API입니다.",
    terms: "rest json 개발자 endpoint 엔드포인트",
    sections: [
      { id: "request", title: "요청하기", terms: "curl url 인증" },
      { id: "catalog", title: "모델·규칙·일정", terms: "models rules schedules config 페이지네이션" },
      { id: "matches", title: "대국과 비교 실험", terms: "matches studies events 기보" },
      { id: "stream", title: "실시간 이벤트", terms: "sse eventsource last-event-id 스트림 재연결" },
      { id: "errors", title: "오류와 제한", terms: "400 404 422 503 오류 상태 코드" },
    ],
  },
  "/privacy": {
    title: "개인정보처리방침",
    description: "Foresight에서 공개하는 대국 기록과 계정 정보를 처리하는 방식을 안내합니다.",
    terms: "privacy 개인정보처리방침 데이터",
    sections: [
      { id: "public-records", title: "공개 대국 기록", terms: "저장 재생 기보" },
      { id: "model-providers", title: "모델 제공자에게 보내는 정보", terms: "프롬프트 제3자 외부 서비스" },
      { id: "site-usage", title: "방문과 계정", terms: "로그인 인증 통계 분석 analytics" },
      { id: "terms", title: "이용약관", terms: "커뮤니티 규칙 약관 terms" },
      { id: "contact", title: "문의" },
    ],
  },
};

export const docGroups: { title: string; pages: DocPage[] }[] = [
  { title: "시작하기", pages: ["/", "/guide"] },
  { title: "Arena", pages: ["/models", "/rules"] },
  { title: "참고", pages: ["/api", "/privacy"] },
];

export function docHref(base: string, page: DocPage, section?: string) {
  return (page === "/" ? base || "/" : `${base}${page}`) + (section ? `#${section}` : "");
}
