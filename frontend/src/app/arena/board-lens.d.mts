import type { Chess, Piece, Square } from "chess.js";

export function checkedKing(chess: Chess): { square: Square; mate: boolean } | null;

export function inspectSquare(chess: Chess, square: Square): {
  piece: Piece | null;
  legal: Square[];
  captures: Square[];
  attacks: Square[];
  defended: Square[];
};
