import type { Match } from "@/features/arena/data/types";
export function matchPgn(match: Pick<Match, "start_fen" | "moves" | "events" | "white" | "black" | "settings">): string;
export function chessComUrl(fen: string): string;
export function lichessUrl(fen: string): string;
