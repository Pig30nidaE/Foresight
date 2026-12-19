import { Chess, type PieceSymbol, type Square, type Move } from "chess.js";
import type { PieceDropHandlerArgs, PositionDataType } from "react-chessboard";
import { fenStringToPositionObject } from "react-chessboard";

export const DEFAULT_START_FEN = new Chess().fen();

/** 기물 없음(편집용). chess.js 기준 FEN. */
export const EMPTY_BOARD_FEN: string = (() => {
  const c = new Chess();
  c.clear();
  return c.fen();
})();

/** 텍스트로 붙여 넣은 FEN을 보드에 반영할 수 있게 정규화. 실패 시 null */
export function applyFenStringToBoard(raw: string): string | null {
  const text = raw.trim();
  if (!text || text.length > 120) return null;
  const [pieces, turn, rights = "-", ep = "-", half = "0", full = "1", extra] = text.split(/\s+/);
  if (extra || (turn !== "b" && turn !== "w") ||
      (ep !== "-" && !(turn === "w" ? /^[a-h]6$/ : /^[a-h]3$/).test(ep)) ||
      !/^\d{1,6}$/.test(half) || !/^\d{1,6}$/.test(full) || Number(full) === 0) return null;
  // A diagram can have missing kings. Relaxed loading also silently drops
  // unknown pieces and duplicate kings, so require a lossless placement.
  const fen = new Chess(text, { skipValidation: true }).fen();
  return fen.startsWith(`${pieces} ${turn} ${rights} `) ? fen : null;
}

export function positionDataToFen(position: PositionDataType): string | null {
  const chess = new Chess();
  chess.clear();
  for (const [sq, data] of Object.entries(position)) {
    const pt = data.pieceType;
    if (pt.length < 2) return null;
    const color = pt[0] === "w" ? "w" : "b";
    const type = pt[1].toLowerCase() as PieceSymbol;
    if (!chess.put({ type, color }, sq as Square)) return null;
  }
  try {
    return chess.fen();
  } catch {
    return null;
  }
}

export function removePieceAtSquareFromFen(fen: string, square: string): string | null {
  const pos = fenStringToPositionObject(fen, 8, 8);
  if (!pos[square]) return fen;
  delete pos[square];
  return positionDataToFen(pos);
}

export function applyPieceDropToFen(
  fen: string,
  args: Pick<PieceDropHandlerArgs, "piece" | "sourceSquare" | "targetSquare">
): string | null {
  const pos = fenStringToPositionObject(fen, 8, 8);
  const { piece, sourceSquare, targetSquare } = args;
  const pt = piece.pieceType;

  if (piece.isSparePiece) {
    if (!targetSquare) return fen;
    pos[targetSquare] = { pieceType: pt };
  } else {
    delete pos[sourceSquare];
    if (targetSquare) {
      pos[targetSquare] = { pieceType: pt };
    }
  }
  return positionDataToFen(pos);
}

function loadChessRelaxed(fen: string): Chess | null {
  try {
    return new Chess(fen);
  } catch {
    try {
      const c = new Chess();
      c.load(fen, { skipValidation: true });
      return c;
    } catch {
      return null;
    }
  }
}

function fenWithTurn(fen: string, turn: "w" | "b"): string {
  const parts = fen.trim().split(/\s+/);
  if (parts.length < 2) return fen;
  parts[1] = turn;
  return parts.join(" ");
}

export function legalTargetsForSquareFromFen(fen: string, square: string): string[] {
  const chess = loadChessRelaxed(fen);
  if (!chess) return [];
  try {
    const piece = chess.get(square as Square);
    if (!piece) return [];
    // Position editor allows moving either side regardless of current turn.
    const forcedTurnFen = fenWithTurn(chess.fen(), piece.color);
    const board = loadChessRelaxed(forcedTurnFen);
    if (!board) return [];
    const moves = board.moves({ square: square as Square, verbose: true });
    return moves.map((m) => m.to);
  } catch {
    return [];
  }
}

export function movePieceOnFenIfLegal(fen: string, from: string, to: string): string | null {
  const r = tryLegalMoveUci(fen, from, to);
  return r?.fen ?? null;
}

/** 합법 이동 시 새 FEN과 UCI(프로모션 시 5글자). 승급 칸은 승급 없이 두면 chess.js가 수를 못 찾으므로 q/r/b/n 순으로 시도. */
export function tryLegalMoveUci(fen: string, from: string, to: string): { fen: string; uci: string } | null {
  const chess = loadChessRelaxed(fen);
  if (!chess) return null;
  try {
    const piece = chess.get(from as Square);
    if (!piece) return null;
    const forcedTurnFen = fenWithTurn(chess.fen(), piece.color);
    const promos: readonly Move["promotion"][] = ["q", "r", "b", "n"];

    const tryPlay = (spec: {
      from: Square;
      to: Square;
      promotion?: Move["promotion"];
    }): { fen: string; uci: string } | null => {
      const board = loadChessRelaxed(forcedTurnFen);
      if (!board) return null;
      try {
        const moved = board.move(spec);
        if (!moved) return null;
        const uci = moved.from + moved.to + (moved.promotion ?? "");
        return { fen: board.fen(), uci };
      } catch {
        return null;
      }
    };

    let r = tryPlay({ from: from as Square, to: to as Square });
    if (r) return r;
    for (const p of promos) {
      r = tryPlay({ from: from as Square, to: to as Square, promotion: p });
      if (r) return r;
    }
    return null;
  } catch {
    return null;
  }
}

function playUcis(start: string, moves: string[], san?: string[]): Chess | null {
  const board = loadChessRelaxed(start);
  if (!board) return null;
  try {
    for (const uci of moves) {
      const move = board.move({
        from: uci.slice(0, 2) as Square,
        to: uci.slice(2, 4) as Square,
        promotion: uci[4] as Move["promotion"],
      });
      san?.push(move.san);
    }
    return board;
  } catch {
    return null;
  }
}

export function fenAfterUcis(start: string, moves: string[]) {
  return playUcis(start, moves)?.fen() ?? null;
}

export function buildPgnFromStartAndUcis(start: string, moves: string[]) {
  return playUcis(start, moves)?.pgn() ?? null;
}

export function recordedLine(start: string, moves: string[]) {
  const san: string[] = [];
  const board = playUcis(start, moves, san);
  return { fen: board?.fen() ?? start, san };
}

export type PgnRecord = { pgn: string | null; start: string; fen: string; moves: string[]; san: string[] };

function replayGame(pgn: string) {
  // Skip escape lines outside comments for playback only. A percent sign
  // inside a multiline note may share a line with its closing brace and moves.
  if (/^%/m.test(pgn)) {
    pgn = pgn.replace(/\{[^}]*\}|;[^\r\n]*|^%[^\r\n]*(?:\r?\n|$)/gm, token => token.startsWith("%") ? "" : token);
  }
  // chess.js only needs FEN for playback, but rejects digits in tag names
  // and escaped quotes in player names. Leave the manuscript's PGN untouched.
  const tag = /\s*^\[([A-Za-z0-9_]+)[ \t]+"((?:[^"\\\r\n]|\\.)*)"\][ \t]*$/my;
  let offset = 0;
  let setup = "";
  for (let match; (match = tag.exec(pgn));) {
    // Tags are case-sensitive in PGN, the lab and python-chess.
    if (match[1] === "FEN") setup = `[FEN "${match[2].trim().replace(/[ \t]+/g, " ")}"]\n\n`;
    offset = tag.lastIndex;
  }
  if (offset) pgn = setup + pgn.slice(offset).trimStart();
  const game = new Chess();
  game.loadPgn(pgn, { strict: false });
  return game;
}

export function readPgnRecord(text: string): PgnRecord | null {
  const pgn = text.trim();
  if (!pgn) return null;
  try {
    const game = replayGame(pgn);
    const hist = game.history({ verbose: true });
    const fen = hist.at(-1)?.after ?? game.fen();
    const moves: string[] = [];
    const san: string[] = [];
    for (const move of hist) {
      moves.push(move.lan);
      san.push(move.san);
    }
    return { pgn, start: hist[0]?.before ?? fen, fen, moves, san };
  } catch {
    return null;
  }
}

export type PgnReplayPosition = { fen: string; san: string; from?: string; to?: string };

/** A short continuation from one specific main-line position. */
export function variationLine(fen: string | undefined, text?: string) {
  const source = text?.trim();
  if (!source) return [];
  if (!fen) return null;
  try {
    const board = new Chess(fen);
    const line: PgnReplayPosition[] = [{ fen, san: "" }];
    // Consume the entire line. A number belongs to the following move, never
    // to the end of the line or to a second number.
    const tokens = /(?:\d+\.(?:\.\.)?\s*)?([^\s.]+)(?:\s+|$)/y;
    while (tokens.lastIndex < source.length) {
      const token = tokens.exec(source)?.[1];
      if (!token) return null;
      const { san, from, to, after } = board.move(token);
      if (san === "--") return null;
      line.push({ fen: after, san, from, to });
    }
    return line;
  } catch {
    return null;
  }
}

/** PGN에서 수가 하나 이상이면 단계별 FEN·SAN 배열, 아니면 null. */
export function positionsFromPgnText(pgn: string): PgnReplayPosition[] | null {
  const trimmed = pgn?.trim();
  if (!trimmed) return null;
  try {
    const hist = replayGame(trimmed).history({ verbose: true });
    if (hist.length === 0) return null;
    const out: PgnReplayPosition[] = [{ fen: hist[0].before, san: "" }];
    for (const { after, san, from, to } of hist) out.push({ fen: after, san, from, to });
    return out;
  } catch {
    return null;
  }
}

