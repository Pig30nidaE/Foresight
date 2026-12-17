import type { RecordClock, RecordTotals } from "@/features/arena/data/types";
import catalog from "../catalog.module.css";

const clocks: [RecordClock, string][] = [["all", "전체"], ["timed", "시간제"], ["untimed", "무한 시간"]];

export const percent = (value: number | null) => (value == null ? "—" : `${value.toFixed(1)}%`);
export const seconds = (ms: number | null) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)}초`);
export const winRate = (row: RecordTotals) => (row.games ? `${Math.round((row.wins + row.draws / 2) / row.games * 100)}%` : "—");

export function ClockFilter({ value, onChange }: { value: RecordClock; onChange: (value: RecordClock) => void }) {
  return <div className={catalog.tabs} role="group" aria-label="시간 조건">{clocks.map(([id, label]) =>
    <button key={id} type="button" aria-pressed={value === id} className={value === id ? catalog.selectedTab : ""} onClick={() => onChange(id)}>{label}</button>)}</div>;
}
