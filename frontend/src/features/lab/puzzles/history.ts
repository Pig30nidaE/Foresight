import type { ReportDrill } from "@/features/user-profile/types";
import type { Attempt } from "../practiceState";

export type Drills = ReadonlyMap<string, ReportDrill>;
export const noDrills: Drills = new Map();

export function missed(attempts: Attempt[], drills: Drills, available: (id: string) => boolean) {
  // Newest first: a later unassisted solve clears an earlier miss.
  const seen = new Set<string>();
  const ids: string[] = [];
  for (const { id, result } of attempts) {
    if (seen.has(id)) continue;
    seen.add(id);
    if (result === "solved") continue;
    if (id.startsWith("mine:") ? drills.has(id) : available(id)) ids.push(id);
  }
  return ids;
}

export function weekSummary(attempts: Attempt[], now: Date, dailyId: string) {
  const date = new Date(now);
  const today = date.setHours(0, 0, 0, 0);
  const tomorrow = date.setDate(date.getDate() + 1);
  date.setTime(today);
  const monday = date.setDate(date.getDate() - (date.getDay() + 6) % 7);
  let total = 0;
  let correct = 0;
  let todayDone = false;
  for (const { id, at, result } of attempts) {
    if (at < monday || at >= tomorrow) continue;
    total++;
    if (result !== "solved") continue;
    correct++;
    if (id === dailyId && at >= today) todayDone = true;
  }
  return { total, correct, todayDone, tomorrow };
}
