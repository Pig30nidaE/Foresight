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

export async function getPlayerProfile(platform: Platform, username: string, signal: AbortSignal) {
  const { data } = await api.get<PlayerProfile>(`/player/${platform}/${encodeURIComponent(username)}`, { signal });
  return data;
}

interface Statistics {
  "first-moves": { white: FirstMoveEntry[]; black: FirstMoveEntry[]; total_games: number };
  "opening-tree": OpeningTreeNode[];
  "opening-best-worst": BestWorstOpenings;
  "time-pressure": TimePressureStats;
}

interface StatisticsRequest {
  platform: Platform;
  username: string;
  timeClass: TimeFilter;
  maxGames: number;
  sinceMs?: number;
  untilMs?: number;
}

export async function getStatistics<K extends keyof Statistics>(
  section: K, request: StatisticsRequest, signal: AbortSignal, side?: "white" | "black",
): Promise<Statistics[K]> {
  const { platform, username, timeClass, maxGames, sinceMs, untilMs } = request;
  const { data } = await api.get<Statistics[K]>(`/stats/${section}/${platform}/${encodeURIComponent(username)}`, {
    params: {
      time_class: timeClass, max_games: maxGames, since_ms: sinceMs, until_ms: untilMs, side,
      // Zero selects each game's time control instead of a fixed 30-second threshold.
      pressure_threshold: section === "time-pressure" ? 0 : undefined,
    },
    signal,
    timeout: 90_000,
  });
  return data;
}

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
