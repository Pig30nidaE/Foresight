import type { MatchSummary } from "./types";

export type RecordRow = { model: string; category: string; games: number; wins: number; draws: number; losses: number };
export function modelRecords(matches: MatchSummary[]): RecordRow[] {
  const rows = new Map<string, RecordRow>();
  for (const match of matches) {
    if (match.mode === "position") continue;
    const rules = match.benchmark === "strength" ? "무시계 실력 평가" : match.benchmark === "timed" ? "시간제" : "이전 규칙";
    const prompt = match.prompt_variant ? `${rules} · ${match.prompt_variant}` : rules;
    const category = match.public_analysis && match.prompt_variant !== "visual" ? `${prompt} · 해설` : prompt;
    for (const model of new Set([match.white, match.black])) {
      const key = `${category}:${model}`;
      const row = rows.get(key) ?? { model, category, games: 0, wins: 0, draws: 0, losses: 0 };
      row.games++;
      if (match.status === "completed" && match.white !== match.black) {
        if (match.result === "1/2-1/2") row.draws++;
        else if (match.result === "1-0" || match.result === "0-1") {
          if (model === (match.result === "1-0" ? match.white : match.black)) row.wins++; else row.losses++;
        }
      }
      rows.set(key, row);
    }
  }
  return [...rows.values()].sort((a, b) => a.model.localeCompare(b.model));
}
