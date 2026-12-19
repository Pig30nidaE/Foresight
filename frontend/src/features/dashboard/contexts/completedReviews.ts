import { validateFen } from "chess.js";
import type { AnalyzedMove, BothPlayersAnalysis, Platform, PlayerAnalysis, ReviewLine } from "@/shared/types";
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
    line.expected_score >= 0 && line.expected_score <= 1 &&
    Number.isInteger(line.wdl?.wins) && Number.isInteger(line.wdl.draws) && Number.isInteger(line.wdl.losses) &&
    line.wdl.wins >= 0 && line.wdl.draws >= 0 && line.wdl.losses >= 0 &&
    line.wdl.wins + line.wdl.draws + line.wdl.losses === 1000 &&
    (line.cp === null || Number.isFinite(line.cp)) && (line.mate === null || Number.isFinite(line.mate)) &&
    Array.isArray(line.pv) && line.pv[0] === line.uci && line.pv.every(uci);
}

function validPlayer(player: PlayerAnalysis, side: AnalyzedMove["color"]) {
  return player?.color === side && typeof player.username === "string" &&
    (player.accuracy === null || (Number.isFinite(player.accuracy) && player.accuracy >= 0 && player.accuracy <= 100)) &&
    Number.isInteger(player.unclassified_moves) && !!player.tier_counts && typeof player.tier_counts === "object" &&
    !Array.isArray(player.tier_counts) && Object.values(player.tier_counts).every(Number.isInteger) &&
    Array.isArray(player.analyzed_moves) && player.analyzed_moves.length === player.total_moves;
}

// Check the main line in one pass without sorting, replaying candidate lines
// or assuming White starts (custom FENs can start with Black).
function validMoves(white: PlayerAnalysis, black: PlayerAnalysis) {
  const total = white.total_moves + black.total_moves;
  if (!total || total > 600) return false;
  const remaining = {
    white: { ...white.tier_counts, unclassified: white.unclassified_moves },
    black: { ...black.tier_counts, unclassified: black.unclassified_moves },
  };
  let next = black.analyzed_moves[0]?.halfmove === 0 ? black : white;
  let previous: string | undefined;
  for (let ply = 0; ply < total; ply++) {
    const move = next.analyzed_moves[ply >> 1];
    if (!move || move.halfmove !== ply || move.color !== next.color ||
        !Number.isInteger(move.move_number) || !uci(move.uci) || typeof move.san !== "string" ||
        (previous === undefined ? typeof move.fen_before !== "string" || !validateFen(move.fen_before).ok
          : move.fen_before !== previous) ||
        typeof move.fen_after !== "string" || !validateFen(move.fen_after).ok ||
        !move.fen_before.includes(next === white ? " w " : " b ") ||
        !move.fen_after.includes(next === white ? " b " : " w ") ||
        (move.tier !== null && (typeof move.tier !== "string" || !Object.hasOwn(next.tier_counts, move.tier))) ||
        (move.annotation !== null && typeof move.annotation !== "string") ||
        !Array.isArray(move.top_moves) || !move.top_moves.every(validLine) ||
        (move.played !== null && (!validLine(move.played) || move.played.uci !== move.uci))) return false;
    remaining[move.color][move.tier ?? "unclassified"]--;
    previous = move.fen_after;
    next = next === white ? black : white;
  }
  return Object.values(remaining.white).every(n => n === 0) && Object.values(remaining.black).every(n => n === 0);
}

// Both live passes and restored games reach the same review UI.
export function validReviewResult(result: BothPlayersAnalysis) {
  const { white_analysis: white, black_analysis: black, opening } = result;
  return typeof result.engine === "string" && Number.isFinite(result.nodes_budget) &&
    (opening == null || (typeof opening === "object" && !Array.isArray(opening) &&
      (opening.name === undefined || typeof opening.name === "string") &&
      (opening.eco === undefined || typeof opening.eco === "string"))) &&
    validPlayer(white, "white") && validPlayer(black, "black") &&
    result.white_player === white.username && result.black_player === black.username && validMoves(white, black);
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
    if (phase !== "refining" || game_id !== entry.gameId || depth !== entry.depth || !validReviewResult(entry.result)) continue;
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
