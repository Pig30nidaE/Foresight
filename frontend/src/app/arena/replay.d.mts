import type { PieceSymbol } from "chess.js";
import type { ArenaEvent, OpeningDraw, OpeningLabel, Review } from "@/features/arena/data/types";

export type Side = "white" | "black";
export type ReplayMove = {
  san: string; uci: string; ply: number | null; plan?: string | null; color: Side;
  captured?: PieceSymbol; notation: string; index: number; duration?: number;
};
export type Replay = {
  positions: string[];
  openings: (OpeningLabel | null)[];
  moves: ReplayMove[];
  rows: { number: number; white?: ReplayMove; black?: ReplayMove }[];
};
export function replayGame(startFen: string, opening: string[], events: ArenaEvent[], labels?: (OpeningLabel | null)[], draw?: OpeningDraw, openingPly?: number): Replay;
export function seekByKey(key: string, index: number, last: number): number | null | undefined;
export function formatMoveTime(ms?: number): string;
export function accuracyBySide(moves: ReplayMove[], reviews: Map<number, Review>, forced: Set<number>): Record<Side, string | null>;
export function materialAt(replay: Replay, index: number): { captured: Record<Side, PieceSymbol[]>; whiteScore: number };
