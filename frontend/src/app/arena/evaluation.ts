import type { Review } from "@/features/arena/data/types";

export function signed(value: number | string) {
  return Number(value) > 0 ? `+${value}` : String(value).replace("-", "−");
}

export function engineEvaluation(review?: Pick<Review, "cp" | "mate" | "wdl">) {
  if (review?.mate != null) {
    // After checkmate, the zero-distance score needs WDL to identify the winner.
    const direction = Math.sign(review.mate || ((review.wdl?.[0] ?? 0) - (review.wdl?.[2] ?? 0)));
    if (direction) return {
      share: direction > 0 ? 100 : 0,
      text: `${direction > 0 ? "+" : "−"}M${Math.abs(review.mate)}`,
      description: `${direction > 0 ? "백" : "흑"} 메이트 ${Math.abs(review.mate)}`,
    };
  } else if (review?.cp != null) {
    const text = signed((review.cp / 100).toFixed(2));
    return { share: 50 + 50 * Math.tanh(review.cp / 400), text, description: `엔진 평가 백 기준 ${text}` };
  }
  return { share: 50, text: "—", description: "엔진 평가 없음" };
}
