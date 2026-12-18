import type { Platform } from "@/shared/types";
import type { QueueItem } from "./AnalysisQueueContext";

export const CACHE_LIMIT = 8;

type CompletedReview = Pick<QueueItem, "id" | "platform" | "gameId" | "pgn" | "depth" | "label" | "dashboardHref" | "result">;

export function reviewId(platform: Platform, gameId: string, depth: number): string {
  return JSON.stringify([platform, gameId, depth]);
}

// Review proofs and transient queue state must not enter or come from storage.
function storedFields({ id, platform, gameId, pgn, depth, label, dashboardHref, result }: CompletedReview): CompletedReview {
  return { id, platform, gameId, pgn, depth, label, dashboardHref, result };
}

export function readCompletedReviews(key: string) {
  const completed = new Map<string, QueueItem>();
  let entries: CompletedReview[];
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return completed;
    entries = JSON.parse(raw);
  } catch {
    return completed;
  }
  if (!Array.isArray(entries)) return completed;
  for (let i = Math.max(0, entries.length - CACHE_LIMIT); i < entries.length; i++) {
    const entry = entries[i];
    if (!entry?.result || entry.id !== reviewId(entry.platform, entry.gameId, entry.depth)) continue;
    const { phase, game_id, depth, white_analysis: white, black_analysis: black } = entry.result;
    if (phase !== "refining" || game_id !== entry.gameId || depth !== entry.depth) continue;
    if (!Array.isArray(white?.analyzed_moves) || white.analyzed_moves.length !== white.total_moves ||
        !Array.isArray(black?.analyzed_moves) || black.analyzed_moves.length !== black.total_moves) continue;
    const totalMoves = white.total_moves + black.total_moves;
    completed.set(entry.id, { ...storedFields(entry), status: "complete", phase, totalMoves, progress: totalMoves, error: null });
  }
  return completed;
}

export function writeCompletedReviews(key: string, reviews: Iterable<QueueItem>) {
  const entries = Array.from(reviews, storedFields);
  try {
    const storage = window.localStorage;
    while (entries.length) {
      try {
        storage.setItem(key, JSON.stringify(entries));
        return;
      } catch (error) {
        if (!(error instanceof DOMException) || error.name !== "QuotaExceededError") throw error;
        // Reduce only the disk copy. Bound repeated serialization even for long games.
        entries.splice(0, Math.ceil(entries.length / 2));
      }
    }
    // A failed replacement leaves the previous value (including deleted games) intact.
    storage.removeItem(key);
  } catch (error) {
    if (!(error instanceof DOMException)) throw error;
    // Browser storage may be disabled. The live queue remains usable.
  }
}
