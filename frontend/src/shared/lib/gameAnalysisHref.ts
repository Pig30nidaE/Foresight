import type { Platform, TimeClass } from "@/shared/types";

const DEFAULT_PLATFORM: Platform = "chess.com";
const DEFAULT_TIME_CLASS: TimeClass = "blitz";

export const REVIEW_DEPTHS = [12, 18, 24] as const;

export function parseReviewDepth(value: unknown) {
  return REVIEW_DEPTHS.find(depth => value === depth || value === String(depth));
}

function parsePlatform(value: string | null | undefined): Platform {
  if (value === "lichess") return "lichess";
  return DEFAULT_PLATFORM;
}

function parseTimeClass(value: string | null | undefined): TimeClass {
  if (value === "bullet" || value === "blitz" || value === "rapid" || value === "classical") {
    return value;
  }
  return DEFAULT_TIME_CLASS;
}

export function parsePlayedAt(value: string | null) {
  if (!value || !/^\d{1,13}$/.test(value)) return undefined;
  return Number(value);
}

export interface BuildGameAnalysisHrefOptions {
  gameId: string;
  platform?: Platform;
  username?: string;
  timeClass?: TimeClass;
  playedAt?: number;
  autoStart?: boolean;
  depth?: number;
}

export function buildGameAnalysisHref({
  gameId,
  platform,
  username,
  timeClass,
  playedAt,
  autoStart,
  depth,
}: BuildGameAnalysisHrefOptions): string {
  const params = new URLSearchParams();
  params.set("gameId", gameId);
  if (platform) params.set("platform", platform);
  if (username) params.set("username", username);
  if (timeClass) params.set("timeClass", timeClass);
  if (playedAt !== undefined && Number.isSafeInteger(playedAt)) params.set("playedAt", String(playedAt));
  if (autoStart) params.set("autostart", "1");
  if (parseReviewDepth(depth)) params.set("depth", String(depth));
  return `/game-analysis?${params.toString()}`;
}

export function buildGameAnalysisHrefFromDashboard(
  dashboardHref: string | null | undefined,
  gameId: string,
  depth?: number,
  playedAt?: string | null,
): string {
  if (!dashboardHref) return buildGameAnalysisHref({ gameId, depth });

  try {
    const parsed = new URL(dashboardHref, "https://foresight.local");
    return buildGameAnalysisHref({
      gameId,
      platform: parsePlatform(parsed.searchParams.get("platform")),
      username: parsed.searchParams.get("username") ?? undefined,
      timeClass: parseTimeClass(parsed.searchParams.get("timeClass")),
      playedAt: playedAt ? Date.parse(playedAt) : parsePlayedAt(parsed.searchParams.get("playedAt")),
      depth,
    });
  } catch {
    return buildGameAnalysisHref({ gameId, depth });
  }
}
