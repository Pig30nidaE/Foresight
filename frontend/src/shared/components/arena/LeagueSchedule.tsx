import type { LeagueDay } from "@/features/arena/data/types";
import styles from "./LeagueSchedule.module.css";

/** Today's date in Korea, where a league day starts, as YYYY-MM-DD. */
export const koreanToday = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
export const addDays = (date: string, days: number) => new Date(Date.parse(date) + days * 86_400_000).toISOString().slice(0, 10);
export const dayLabel = (date: string) => new Date(date).toLocaleDateString("ko-KR", { timeZone: "UTC", month: "long", day: "numeric" });
const weekday = (date: string) => new Date(date).toLocaleDateString("ko-KR", { timeZone: "UTC", weekday: "short" });

/** "하루 4~5판" for the days from today on. */
export function dailyRate(counts: number[]) {
  if (!counts.length) return "";
  const low = Math.min(...counts), high = Math.max(...counts);
  return `하루 ${low === high ? high : `${low}~${high}`}판`;
}

export default function LeagueSchedule({ days }: { days: LeagueDay[] }) {
  const today = koreanToday();
  return <ol className={styles.days} aria-label="날짜별 경기 수">{days.map(day => <li key={day.date} data-today={day.date === today || undefined} data-past={day.date < today || undefined}>
    <time dateTime={day.date}>{day.date === today ? "오늘" : `${dayLabel(day.date)} (${weekday(day.date)})`}</time>
    <strong>{day.date === today ? `${day.started} / ${day.games}판` : `${day.games}판`}</strong>
  </li>)}</ol>;
}
