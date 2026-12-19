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
  const uci = solution.trim().toLowerCase().split(/\s+/, 129);
  if (uci.length > 128 || !uci.every(move => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move))) return null;
  try {
    const chess = validatedPosition(fen);
    const moves: Move[] = [];
    for (const code of uci) {
      // move() itself rejects moves after checkmate or stalemate. The other
      // draws can still have legal moves, but must end the exercise.
      if (chess.isDrawByFiftyMoves() || chess.isThreefoldRepetition() || chess.isInsufficientMaterial()) return null;
      const move = chess.move({ from: code.slice(0, 2), to: code.slice(2, 4), promotion: code[4] });
      // chess.js ignores an extraneous promotion on a non-promoting move.
      if (move.lan !== code) return null;
      moves.push(move);
    }
    return moves;
  } catch {
    return null;
  }
}
