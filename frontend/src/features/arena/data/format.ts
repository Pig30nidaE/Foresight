import type { PromptVariant, RuntimeModel, TimeControl } from "./types";

export const promptOptions: { id: PromptVariant; label: string }[] = [
  { id: "baseline", label: "기존 지시문 · UCI (V10)" },
  { id: "uci", label: "적응형 · UCI" },
  { id: "mixed", label: "적응형 · 최근 8수 SAN + 합법 수 UCI" },
  { id: "san", label: "적응형 · 최근 수와 합법 수 SAN (순위 힌트 없음)" },
  { id: "visual", label: "시각화 · SAN · 예상 수순과 공개 해설 (JSON)" },
];

export function analysisNotice(models: RuntimeModel[], white: string, black: string, visual: boolean) {
  const annotated = models.some(m => (m.provider === "baze" || m.provider === "anthropic") && (m.id === white || m.id === black));
  if (!annotated && !visual) return null;
  return `${annotated ? "BAZE·Anthropic 참가 대국은 모든 방식에서" : "시각화 방식은"} 양쪽에 착수와 함께 해설과 예상 수순을 요청합니다. 별도 호출은 없지만 출력 비용이 늘 수 있습니다.`;
}

export function timeControlLabel({ initial_ms, increment_ms }: TimeControl) {
  const minutes = initial_ms / 60_000;
  return `각 모델 ${minutes}분 (${minutes}+${increment_ms / 1_000})`;
}

/** A registry ID without its provider prefix or disambiguating hash, for display only. */
export function modelName(id: string) {
  return id.replace(/^(?:alibaba|anthropic|baze|cerebras|google|groq|lg|meta|nvidia|ollama|openai|upstage|vercel|vertex)-/, "").replace(/--[0-9a-f]{16}$/, "");
}

export function modelReason(reason: string | null) {
  if (!reason) return "사용할 수 없음";
  if (reason.includes("_BASE_URL")) return "로컬 모델 서버 주소가 설정되지 않음";
  if (reason.includes("_API_KEY")) return "제공자 API 키가 서버에 설정되지 않음";
  if (reason.includes("GOOGLE_CLOUD_PROJECT")) return "Google Cloud 프로젝트 ID 설정 확인 필요";
  if (reason.includes("GOOGLE_CLOUD_LOCATION")) return "Google Cloud 리전 설정 확인 필요";
  if (reason.toLowerCase().includes("inactive") || reason.toLowerCase().includes("not active")) return "활성화 요청이 꺼져 있음";
  if (reason.includes("allowlist")) return "운영자의 허용 목록 설정 필요";
  if (reason.includes("Native medium")) return "필요한 추론 수준을 지원하지 않음";
  if (reason.includes("Provider adapter")) return "연동 및 접근 권한 확인 전";
  return reason;
}

/** Why a match ended, or why a request failed. */
export const reasonLabels: Record<string, string> = {
  completed: "종료", interrupted: "중단", limit: "한도 도달", resignation: "GG · 항복",
  checkmate: "체크메이트", stalemate: "스테일메이트", insufficient_material: "기물 부족",
  seventyfive_moves: "75수 규칙", fivefold_repetition: "동일 포지션 5회 반복",
  fifty_moves: "50수 규칙", threefold_repetition: "동일 포지션 3회 반복",
  call_limit: "모델 호출 한도 도달 (승패 없음)", invalid_move: "유효한 수를 내지 못해 규칙패",
  input_token_limit: "다음 요청의 입력 예산 부족 (승패 없음)", output_token_limit: "이번 차례의 출력 예산 부족 (이후 차례 예약분 제외)",
  usage_unavailable: "토큰 사용량을 확인할 수 없어 중단",
  position_complete: "한 수 비교 완료", policy_changed: "대국 규칙 변경으로 시작 중단",
  time_forfeit: "시간 초과 승패", time_insufficient_material: "시간 초과 · 상대방의 체크메이트 가능 기물 부족으로 무승부",
  engine_adjudication: "이전 규칙: 엔진 판정승 (모델 항복 아님)",
  operator_adjudication: "운영자 판정승 (승부가 기운 대국을 조기 종료)",
  worker_restart: "서버 재시작", operator_cancelled: "운영자가 대국을 중단했습니다", format: "수 형식 오류", illegal: "둘 수 없는 수",
  review_engine_unavailable: "분석 엔진을 사용할 수 없습니다", review_failed: "분석에 실패했습니다",
  provider_auth: "모델 제공자 인증 실패. 서버의 API 키를 확인하세요",
  provider_verification_required: "Vercel AI Gateway에 결제 수단을 등록하세요",
  provider_unavailable: "모델 제공자를 사용할 수 없습니다",
  provider_quota: "모델 제공자 사용 한도에 도달했습니다",
  provider_rate_limit: "모델 제공자 요청 한도에 도달했습니다",
  provider_output_limit: "모델 출력 한도에 도달했습니다",
  provider_timeout: "모델 응답 시간이 초과되었습니다",
  provider_stream_interrupted: "모델 응답 연결이 끊겼습니다",
  provider_refusal: "모델이 응답을 거부했습니다",
  provider_incomplete: "모델 응답이 완료되지 않았습니다",
};
