import type { PromptVariant, RuntimeModel, TimeControl } from "./types";

export const promptOptions: { id: PromptVariant; label: string }[] = [
  { id: "baseline", label: "기존 지시문 · UCI (V10)" },
  { id: "uci", label: "적응형 · UCI" },
  { id: "mixed", label: "적응형 · 최근 8수 SAN + 합법 수 UCI" },
  { id: "san", label: "적응형 · 최근 수와 합법 수 SAN (순위 힌트 없음)" },
  { id: "visual", label: "시각화 · 예상 수순과 공개 해설 (JSON)" },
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
export function modelReason(reason: string | null) {
  if (!reason) return "사용할 수 없음";
  if (reason.includes("_API_KEY")) return "제공자 API 키가 서버에 설정되지 않음";
  if (reason.includes("GOOGLE_CLOUD_PROJECT")) return "Google Cloud 프로젝트 ID 설정 확인 필요";
  if (reason.includes("GOOGLE_CLOUD_LOCATION")) return "Google Cloud 리전 설정 확인 필요";
  if (reason.toLowerCase().includes("inactive") || reason.toLowerCase().includes("not active")) return "활성화 요청이 꺼져 있음";
  if (reason.includes("allowlist")) return "운영자의 허용 목록 설정 필요";
  if (reason.includes("Native medium")) return "필요한 추론 수준을 지원하지 않음";
  if (reason.includes("Provider adapter")) return "연동 및 접근 권한 확인 전";
  return reason;
}
