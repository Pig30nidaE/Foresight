import api from "@/shared/lib/api";
import type { Platform, PlayerProfile } from "@/shared/types";
import type { TimeFilter } from "./records";
import type {
  FirstMoveEntry,
  OpeningTreeNode,
  BestWorstOpenings,
  TimePressureStats,
  GameSummaryItem,
} from "./types";

export async function getPlayerProfile(platform: Platform, username: string) {
  const { data } = await api.get<PlayerProfile>(`/player/${platform}/${encodeURIComponent(username)}`);
  return data;
}

// ────────────────────────────────────────────
// First Moves
// ────────────────────────────────────────────
export const getFirstMoveStats = async (
  platform: Platform,
  username: string,
  timeClass: TimeFilter = "blitz",
  sinceMs?: number,
  untilMs?: number,
  maxGames = 300,
) => {
  const params: Record<string, unknown> = { time_class: timeClass, max_games: maxGames };
  if (sinceMs) params.since_ms = sinceMs;
  if (untilMs) params.until_ms = untilMs;
  const { data } = await api.get(`/stats/first-moves/${platform}/${encodeURIComponent(username)}`, { params, timeout: 90_000 });
  return data as { white: FirstMoveEntry[]; black: FirstMoveEntry[]; total_games: number };
};

// ────────────────────────────────────────────
// Opening Tree
// ────────────────────────────────────────────
export const getOpeningTree = async (
  platform: Platform,
  username: string,
  timeClass: TimeFilter = "blitz",
  sinceMs?: number,
  untilMs?: number,
  side?: "white" | "black",
  maxGames = 300,
) => {
  const params: Record<string, unknown> = { time_class: timeClass, max_games: maxGames };
  if (sinceMs) params.since_ms = sinceMs;
  if (untilMs) params.until_ms = untilMs;
  if (side) params.side = side;
  const { data } = await api.get(`/stats/opening-tree/${platform}/${encodeURIComponent(username)}`, { params, timeout: 90_000 });
  return data as OpeningTreeNode[];
};

export const getBestWorstOpenings = async (
  platform: Platform,
  username: string,
  timeClass: TimeFilter = "blitz",
  sinceMs?: number,
  untilMs?: number,
  maxGames = 300,
) => {
  const params: Record<string, unknown> = { time_class: timeClass, max_games: maxGames };
  if (sinceMs) params.since_ms = sinceMs;
  if (untilMs) params.until_ms = untilMs;
  const { data } = await api.get(`/stats/opening-best-worst/${platform}/${encodeURIComponent(username)}`, { params, timeout: 90_000 });
  return data as BestWorstOpenings;
};

// ────────────────────────────────────────────
// Time Pressure
// ────────────────────────────────────────────
export const getTimePressure = async (
  platform: Platform,
  username: string,
  timeClass: TimeFilter = "blitz",
  sinceMs?: number,
  untilMs?: number,
  maxGames = 300,
): Promise<TimePressureStats> => {
  const params: Record<string, unknown> = { time_class: timeClass, max_games: maxGames };
  if (sinceMs) params.since_ms = sinceMs;
  if (untilMs) params.until_ms = untilMs;
  const { data } = await api.get(`/stats/time-pressure/${platform}/${encodeURIComponent(username)}`, { params, timeout: 90_000 });
  return data as TimePressureStats;
};

// ────────────────────────────────────────────
// 전적 조회
// ────────────────────────────────────────────
export const getRecentGamesList = async (
  platform: Platform,
  username: string,
  timeClass?: TimeFilter,
  maxGames = 50,
  { sinceMs, untilMs, refresh, signal }: {
    sinceMs?: number; untilMs?: number; refresh?: boolean; signal?: AbortSignal;
  } = {},
): Promise<GameSummaryItem[]> => {
  const { data } = await api.get<GameSummaryItem[]>(`/games/${platform}/${encodeURIComponent(username)}`, {
    params: { time_class: timeClass, max_games: maxGames, since_ms: sinceMs, until_ms: untilMs, refresh: refresh || undefined },
    signal,
    timeout: 90_000,
  });
  return data;
};

export function gameLookup(platform: Platform, username: string, control: TimeFilter, gameId: string, playedAt?: number) {
  return {
    queryKey: ["game-analysis-page", platform, username.toLowerCase(), control, gameId, playedAt],
    queryFn: async ({ signal }: { signal: AbortSignal }) => {
      // Legacy links have no timestamp. New ones need not scan the player's history.
      const games = playedAt === undefined
        ? await getRecentGamesList(platform, username, control, 180, { signal })
        : await getRecentGamesList(platform, username, control, 10, {
          sinceMs: Math.max(0, playedAt - 1), untilMs: playedAt + 1, signal,
        });
      return games.find(game => game.game_id === gameId) ?? null;
    },
  };
}
