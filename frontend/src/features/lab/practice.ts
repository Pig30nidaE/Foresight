import { Chess, type Move } from "chess.js";
import { TRAP, validatedPosition } from "./analysis/game";

export type Copy = { ko: string; en: string };
export const text = (ko: string, en: string): Copy => ({ ko, en });
export const numberLabel = (n: number) => String(n).padStart(2, "0");

export function notation(pgn: string) {
  const chess = new Chess();
  chess.loadPgn(pgn);
  return chess.history({ verbose: true });
}
export const trap = notation(TRAP);

export function moveLabel(move: Move) {
  return `${move.before.split(" ")[5]}${move.color === "w" ? "." : "..."} ${move.san}`;
}

// Never let the permissive SAN parser silently turn an invalid UCI solution into a different move.
export function readLine(fen: string, solution: string): Move[] | null {
  const uci = solution.trim().toLowerCase().split(/\s+/);
  if (uci.length > 128 || !uci.every(move => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move))) return null;
  let chess: Chess;
  try {
    chess = validatedPosition(fen);
  } catch {
    return null;
  }
  const moves: Move[] = [];
  for (const code of uci) {
    if (chess.isGameOver()) return null;
    const move = chess.moves({ verbose: true, square: code.slice(0, 2) as Move["from"] }).find(m => m.lan === code);
    if (!move) return null;
    moves.push(chess.move(move));
  }
  return moves;
}
