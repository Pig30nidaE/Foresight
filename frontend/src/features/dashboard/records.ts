import { Clock3, Crown, Timer, Zap } from "lucide-react";
import type { GameResult, Platform, TimeClass } from "@/shared/types";
import type { GameSummaryItem } from "./types";

export type TimeFilter = "all" | TimeClass;
export type Side = "white" | "black";
export const controls = ["rapid", "blitz", "bullet", "classical"] as const;
export const controlIcons = { rapid: Clock3, blitz: Zap, bullet: Timer, classical: Crown };

export function isTimeClass(value?: string | null): value is TimeClass {
  return controls.some((control) => control === value);
}

export function dashboardHref(platform: Platform, username: string, control: TimeFilter = "all", focusGameId?: string, playedAt?: number) {
  const params = new URLSearchParams({ platform, username });
  if (control !== "all") params.set("timeClass", control);
  if (focusGameId) params.set("focusGameId", focusGameId);
  if (playedAt !== undefined && Number.isSafeInteger(playedAt)) params.set("playedAt", String(playedAt));
  return `/dashboard?${params}`;
}

export function shortDate(date: Date) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${month}.${String(date.getDate()).padStart(2, "0")}`;
}

export function signed(change: number | null) {
  if (change === null) return "—";
  return change < 0 ? `−${-change}` : `+${change}`;
}

export const recordBatch = 100;
export type RecordCursor = { untilMs: number; seen: string[] };

// The provider's upper bound is inclusive. Several Chess.com games can share
// an end second, so subtracting a millisecond would skip the rest of that group.
export function nextRecordCursor(games: GameSummaryItem[], previous?: RecordCursor): RecordCursor | undefined {
  const last = games.at(-1)?.played_at;
  if (games.length !== recordBatch || !last) return;
  const untilMs = Date.parse(last);
  if (!Number.isFinite(untilMs)) return;
  const seen = previous?.untilMs === untilMs ? [...previous.seen] : [];
  for (let i = games.length - 1; i >= 0 && games[i].played_at === last; --i) {
    seen.push(games[i].game_id);
  }
  return { untilMs, seen };
}

export function recordPage(games: GameSummaryItem[], cursor?: RecordCursor) {
  if (!cursor) return games;
  const fresh = games.filter(game => !cursor.seen.includes(game.game_id));
  return fresh.length > recordBatch ? fresh.slice(0, recordBatch) : fresh;
}

export interface RecordRow {
  game: GameSummaryItem;
  control: TimeClass;
  side: Side;
  date: Date | null;
  rating: number | null;
  change: number | null;
}

/** Chess.com reports post-game ratings; Lichess reports the starting rating plus a change. */
export function gameRows(games: GameSummaryItem[], username: string): RecordRow[] {
  const rows: RecordRow[] = [];
  const previous = new Map<TimeClass, number>();
  const player = username.toLowerCase();
  for (let i = games.length - 1; i >= 0; --i) {
    const game = games[i];
    const control = game.time_class;
    if (!isTimeClass(control)) continue;
    const side = game.white.toLowerCase() === player ? "white" : "black";
    const reported = game[`rating_${side}`];
    let rating = null;
    let change = null;
    if (game.rated !== false) {
      if (game.platform === "lichess") {
        change = game.rating_change ?? null;
        if (reported != null) rating = reported + (change ?? 0);
      } else if (reported == null) {
        // A rated game with no score breaks the delta chain. A casual game does not.
        previous.delete(control);
      } else {
        const before = previous.get(control);
        rating = reported;
        if (before != null) change = rating - before;
        previous.set(control, rating);
      }
    }
    const timestamp = game.played_at ? Date.parse(game.played_at) : NaN;
    rows.push({ game, control, side, rating, change, date: Number.isFinite(timestamp) ? new Date(timestamp) : null });
  }
  return rows.reverse();
}

export type RecordCounts = Record<GameResult, number>;
export function winRate(counts: RecordCounts) {
  const total = counts.win + counts.draw + counts.loss;
  return total ? `${Math.round(100 * counts.win / total)}%` : "—";
}

interface OpeningRecord {
  name: string;
  games: number;
  wins: number;
}

export interface RecordSummary {
  total: RecordCounts;
  sides: Record<Side, RecordCounts>;
  recent: RecordRow[];
  openings: OpeningRecord[];
}

export function summary(rows: RecordRow[]): RecordSummary {
  const counts = () => ({ win: 0, draw: 0, loss: 0 });
  const total = counts();
  const sides = { white: counts(), black: counts() };
  const openings = new Map<string, OpeningRecord>();
  const recent = rows.slice(0, 20);
  for (const { game, side } of recent) {
    total[game.result]++;
    sides[side][game.result]++;
    const name = game.opening_name?.split(":", 1)[0].trim() || game.opening_eco;
    if (!name) continue;
    const opening = openings.get(name) ?? { name, games: 0, wins: 0 };
    opening.games++;
    if (game.result === "win") opening.wins++;
    openings.set(name, opening);
  }
  return { total, sides, recent, openings: [...openings.values()].sort((a, b) => b.games - a.games).slice(0, 4) };
}

export interface RatingPoint { rating: number; date: Date }

export function ratingHistory(rows: RecordRow[], updatedAt: number) {
  const since = updatedAt - 30 * 86_400_000;
  const points: Record<TimeClass, RatingPoint[]> = { rapid: [], blitz: [], bullet: [], classical: [] };
  for (let i = rows.length - 1; i >= 0; --i) {
    const { control, rating, change, date } = rows[i];
    if (rating == null || !date || date.getTime() < since || date.getTime() > updatedAt) continue;
    const series = points[control];
    if (!series.length && change != null) series.push({ date, rating: rating - change });
    series.push({ date, rating });
  }
  return points;
}
