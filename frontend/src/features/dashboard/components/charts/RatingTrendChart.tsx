import { useTranslation } from "@/shared/lib/i18n";
import { shortDate, type RatingPoint } from "../../records";
import styles from "../../records.module.css";

export default function RatingTrendChart({ points }: { points: RatingPoint[] }) {
  const { language } = useTranslation();
  if (!points.length) return <div className={styles.noTrend}>
    {language === "en" ? "No recent rated games" : "최근 레이팅 대국이 없습니다."}
  </div>;
  let low = points[0].rating;
  let high = low;
  for (const { rating } of points) {
    low = Math.min(low, rating);
    high = Math.max(high, rating);
  }
  const end = points.length - 1;
  const x = (index: number) => end ? 2 + (298 * index) / end : 152;
  const y = (rating: number) => high === low ? 43 : 76 - (66 * (rating - low)) / (high - low);
  const line = points.map(({ rating }, index) => `${x(index)},${y(rating)}`).join(" ");
  return <figure className={styles.trend}>
    <svg viewBox="0 0 304 86" preserveAspectRatio="none" role="img"
      aria-label={`${language === "en" ? "Rating range" : "레이팅 범위"} ${low}–${high}`}>
      <path d="M0 21.5H304 M0 43H304 M0 64.5H304" stroke="currentColor" strokeDasharray="3 4" opacity=".18" />
      {end > 0 && <>
        <polygon points={`2,86 ${line} 300,86`} fill="currentColor" opacity=".065" />
        <polyline points={line} stroke="currentColor" strokeWidth="2" fill="none" strokeLinejoin="round" />
      </>}
      <line x1={x(end)} x2={x(end)} y2="86" stroke="currentColor" opacity=".35" />
      <circle cx={x(end)} cy={y(points[end].rating)} r="3.5" fill="currentColor" />
    </svg>
    <figcaption><span>{shortDate(points[0].date)}</span>{end > 0 && shortDate(points[end].date)}</figcaption>
  </figure>;
}
