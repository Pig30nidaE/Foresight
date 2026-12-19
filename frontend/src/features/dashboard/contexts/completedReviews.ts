import type { AnalyzedMove, Platform, PlayerAnalysis, ReviewLine } from "@/shared/types";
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

function uci(value: string) {
  return typeof value === "string" && /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(value);
}

function validLine(line: ReviewLine) {
  return !!line && uci(line.uci) && typeof line.san === "string" && typeof line.pv_san === "string" &&
    Number.isInteger(line.rank) && Number.isInteger(line.depth) && Number.isFinite(line.expected_score) &&
    Number.isFinite(line.wdl?.wins) && Number.isFinite(line.wdl.draws) && Number.isFinite(line.wdl.losses) &&
    (line.cp === null || Number.isFinite(line.cp)) && (line.mate === null || Number.isFinite(line.mate)) &&
    Array.isArray(line.pv) && line.pv[0] === line.uci && line.pv.every(uci);
}

function validPlayer(player: PlayerAnalysis, side: AnalyzedMove["color"]) {
  return player?.color === side && typeof player.username === "string" &&
    (player.accuracy === null || Number.isFinite(player.accuracy)) &&
    Number.isInteger(player.unclassified_moves) && !!player.tier_counts && typeof player.tier_counts === "object" &&
    !Array.isArray(player.tier_counts) && Object.values(player.tier_counts).every(Number.isInteger) &&
    Array.isArray(player.analyzed_moves) && player.analyzed_moves.length === player.total_moves;
}

// Check the main line in one pass without sorting, replaying candidate lines
// or assuming White starts (custom FENs can start with Black).
function validMoves(white: PlayerAnalysis, black: PlayerAnalysis) {
  const total = white.total_moves + black.total_moves;
  if (!total || total > 600) return false;
  let next = black.analyzed_moves[0]?.halfmove === 0 ? black : white;
  let previous: string | undefined;
  for (let ply = 0; ply < total; ply++) {
    const move = next.analyzed_moves[ply >> 1];
    if (!move || move.halfmove !== ply || move.color !== next.color ||
        !Number.isInteger(move.move_number) || !uci(move.uci) || typeof move.san !== "string" ||
        typeof move.fen_before !== "string" || !move.fen_before || typeof move.fen_after !== "string" || !move.fen_after ||
        (previous !== undefined && move.fen_before !== previous) ||
        (move.tier !== null && (typeof move.tier !== "string" || !Object.hasOwn(next.tier_counts, move.tier))) ||
        (move.annotation !== null && typeof move.annotation !== "string") ||
        !Array.isArray(move.top_moves) || !move.top_moves.every(validLine) ||
        (move.played !== null && (!validLine(move.played) || move.played.uci !== move.uci))) return false;
    previous = move.fen_after;
    next = next === white ? black : white;
  }
  return true;
}

export function readCompletedReviews(key: string, supportedDepths: readonly number[]) {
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
    if (!entry?.result || (entry.platform !== "lichess" && entry.platform !== "chess.com") ||
        typeof entry.gameId !== "string" || !entry.gameId || typeof entry.pgn !== "string" || !entry.pgn.trim() ||
        typeof entry.label !== "string" || !supportedDepths.includes(entry.depth) ||
        entry.id !== reviewId(entry.platform, entry.gameId, entry.depth)) continue;
    const { phase, game_id, depth, white_analysis: white, black_analysis: black } = entry.result;
    if (phase !== "refining" || game_id !== entry.gameId || depth !== entry.depth ||
        typeof entry.result.engine !== "string" || !Number.isFinite(entry.result.nodes_budget) ||
        !validPlayer(white, "white") || !validPlayer(black, "black") ||
        entry.result.white_player !== white.username || entry.result.black_player !== black.username ||
        !validMoves(white, black)) continue;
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
