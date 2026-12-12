import { SQUARES } from "chess.js";

export function checkedKing(chess) {
  if (!chess.isCheck()) return null;
  const [square] = chess.findPiece({ type: "k", color: chess.turn() });
  return { square, mate: chess.isCheckmate() };
}

// Attack geometry is deliberately separate from legal moves: pinned pieces still
// attack squares, and pawns attack diagonally rather than in their move direction.
export function inspectSquare(chess, square) {
  const piece = chess.get(square);
  if (!piece) return { piece: null, legal: [], captures: [], attacks: [], defended: [] };
  const moves = piece.color === chess.turn() ? chess.moves({ square, verbose: true }) : [];
  const legal = [...new Set(moves.map((move) => move.to))];
  const captures = [...new Set(moves.filter(move => move.isCapture() || move.isEnPassant()).map(move => move.to))];
  const attacked = SQUARES.filter((target) => chess.attackers(target, piece.color).includes(square));
  const defended = attacked.filter((target) => chess.get(target)?.color === piece.color);
  return { piece, legal, captures, attacks: attacked.filter((target) => !defended.includes(target)), defended };
}
