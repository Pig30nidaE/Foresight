import { Chess, DEFAULT_POSITION, type Move, type Square } from "chess.js";
import type { StudyRevision } from "./studies";

export const MAX_PGN = 200_000;
const MAX_PLY = 600;
const MAX_MOVES = 2000;
const MAX_BRANCH_DEPTH = 32;

export type PlayedMove = Pick<Move, "from" | "to" | "san" | "lan" | "color"> & { number: number };
export type Position = {
  fen: string;
  move?: PlayedMove;
  next: Position[];
  comment: string;
  nags: string[];
};

// line[0] is the root. Navigation only moves the cursor; selecting a different
// continuation never overwrites the original main line or its annotations.
export type Analysis = {
  line: Position[];
  ply: number;
  headers: Record<string, string>;
  study?: StudyRevision;
  title?: string;
};

export const TRAP = '[Opening "Philidor Defense · Légal’s Trap"]\n\n1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 Bxd1 (5... dxe5 6. Qxg4) 6. Bxf7+ Ke7 7. Nd5# 1-0';

export function validatedPosition(fen: string): Chess {
  const fields = fen.trim().split(/\s+/);
  if (fen.length > 120 || fields.length !== 6 || !fields.slice(4).every(s => /^\d{1,6}$/.test(s))
    || !/^(?:-|K?Q?k?q?)$/.test(fields[2])) throw Error("Invalid FEN");
  const game = new Chess(fields.join(" "));
  const previous = game.turn() === "w" ? "b" : "w";
  if (game.isAttacked(game.findPiece({ type: "k", color: previous })[0], game.turn())) throw Error("Illegal check");
  for (const side of ["w", "b"] as const) {
    const rank = side === "w" ? 1 : 8;
    const rights = game.getCastlingRights(side);
    const has = (file: string, type: string) => {
      const piece = game.get(`${file}${rank}` as Square);
      return piece?.type === type && piece.color === side;
    };
    if ((rights.k || rights.q) && (!has("e", "k") || (rights.k && !has("h", "r")) || (rights.q && !has("a", "r")))) {
      throw Error("Invalid castling rights");
    }
    if (game.findPiece({ color: side, type: "p" }).length > 8 || game.board().flat().filter(p => p?.color === side).length > 16) {
      throw Error("Too many pieces");
    }
  }
  if (fields[3] !== "-") {
    const file = fields[3][0];
    const pawn = game.get(`${file}${previous === "b" ? 5 : 4}` as Square);
    if (pawn?.type !== "p" || pawn.color !== previous || game.get(fields[3] as Square) || game.get(`${file}${previous === "b" ? 7 : 2}` as Square)) {
      throw Error("Invalid en passant square");
    }
  }
  return game;
}

function root(board: Chess): Position {
  return { fen: board.fen(), next: [], comment: "", nags: [] };
}

export function fromFen(fen = DEFAULT_POSITION): Analysis {
  return { line: [root(validatedPosition(fen))], ply: 0, headers: {} };
}

function child(move: Move, number: number): Position {
  const { from, to, color, san, lan, after } = move;
  return { fen: after, move: { from, to, color, san, lan, number }, next: [], comment: "", nags: [] };
}

function extend(line: Position[], path: number[] = []) {
  let last = line[line.length - 1];
  while (last.next.length) {
    last = last.next[path[line.length - 1] ?? 0];
    if (!last) throw Error("Missing variation");
    line.push(last);
  }
  if (path.length >= line.length) throw Error("Missing variation");
  return line;
}

const resultToken = /^(?:1-0|0-1|1\/2-1\/2|\*)$/;
const encodedNote = "%lab-note ";

function decodeNote(note: string) {
  if (note.startsWith(encodedNote)) {
    try {
      const decoded: unknown = JSON.parse(note.slice(encodedNote.length));
      if (typeof decoded === "string") return decoded;
    } catch {
      // Ordinary imported comments may begin with the marker.
    }
  }
  return note;
}

function appendNote(existing: string | undefined, note: string) {
  return existing ? existing + "\n" + note : note;
}

// chess.js validates the moves, but its loadPgn discards RAVs. Each '(' starts
// at the parent of the preceding move, not at the position after that move.
export function fromPgn(text: string, ply?: number, path?: number[]): Analysis {
  if (text.length > MAX_PGN || !text.trim() || text.includes("\0")) throw Error("Invalid PGN");
  const headers: Record<string, string> = Object.create(null);
  // The storage reader consumes whole tag lines. A move after a tag on
  // that line would disappear; a second tag would become part of its value.
  const tags = /\s*^(?:%[^\r\n]*|\[([A-Za-z0-9_]+)[ \t]+"((?:[^"\\\r\n]|\\.)*)"\][ \t]*$)/my;
  if (text.startsWith("\uFEFF")) text = text.slice(1);
  let offset = 0;
  for (let match; (match = tags.exec(text));) {
    if (match[1]) headers[match[1]] = match[2].replace(/\\(["\\])/g, "$1");
    offset = tags.lastIndex;
  }
  if (headers.Variant && !/^(standard|normal|chess)$/i.test(headers.Variant)) throw Error("Unsupported variant");
  const board = validatedPosition(headers.FEN ?? DEFAULT_POSITION);
  const start = root(board);
  type Frame = { current: Position; parent?: Position; depth: number; board: Chess; intro?: string };
  let frame: Frame = { current: start, depth: 0, board };
  const stack: Frame[] = [];
  const tokens = /\s+|;[^\n\r]*|^%[^\n\r]*|\{[^}]*\}|[()*]|\$\d+|\d+\.{1,3}|\.{3}|[^\s;{}()$*%]+/my;
  tokens.lastIndex = offset;
  let count = 0;
  let awaitingMove = false;
  let result: string | undefined;
  while (tokens.lastIndex < text.length) {
    const token = tokens.exec(text)?.[0];
    if (!token) throw Error("Malformed PGN");
    const { current, parent, depth }: Frame = frame;
    if (/^[\s%]/.test(token)) {
      // Count CRLF as a single break, and standalone CR as one too.
      if (count && tokens.lastIndex < text.length && /(?:\n|\r(?!\n))[ \t]*[\r\n]/.test(token)) {
        throw Error("Unexpected text after game boundary");
      }
      continue;
    }
    if (token.startsWith("{") || token.startsWith(";")) {
      const note = decodeNote((token.startsWith(";") ? token.slice(1) : token.slice(1, -1)).trim());
      if (!note) continue;
      if (stack.length && !parent) frame.intro = appendNote(frame.intro, note);
      else current.comment = appendNote(current.comment, note);
    } else if (result) {
      throw Error("Only one game is supported");
    } else if (/^(?:\d+\.{1,3}|\.{3})$/.test(token)) {
      awaitingMove = true;
    } else if (awaitingMove && (token === "(" || token === ")" || resultToken.test(token))) {
      throw Error("Missing PGN move");
    } else if (resultToken.test(token)) {
      if (stack.length) throw Error("Unexpected result in variation");
      result = token;
    } else if (token === "(") {
      if (!parent || stack.length >= MAX_BRANCH_DEPTH) throw Error("Invalid variation");
      stack.push(frame);
      frame = { current: parent, depth: depth - 1, board: new Chess(parent.fen) };
    } else if (token === ")") {
      const outer = stack.pop();
      if (!outer || !parent) throw Error("Invalid variation");
      frame = outer;
    } else if (/^(\$\d+|[?!]{1,2})$/.test(token)) {
      if (!parent || token.length > 4 || current.nags.length > 16) throw Error("Invalid annotation");
      current.nags.push(token);
    } else {
      if (++count > MAX_MOVES || depth >= MAX_PLY || token.length > 16) throw Error("Oversized game");
      const game = frame.board;
      const number = game.moveNumber();
      const suffix = token.match(/[!?]{1,2}$/)?.[0];
      const san = (suffix ? token.slice(0, -suffix.length) : token).replaceAll("0", "O");
      if (san === "--") throw Error("Null move");
      const move = /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(san)
        ? game.move({ from: san.slice(0, 2), to: san.slice(2, 4), promotion: san[4] })
        : game.move(san, { strict: true });
      const next = child(move, number);
      awaitingMove = false;
      if (frame.intro) next.comment = frame.intro;
      if (suffix) next.nags.push(suffix);
      current.next.push(next);
      frame = { current: next, parent: current, depth: depth + 1, board: game };
    }
  }
  if (stack.length || awaitingMove || (!count && !headers.FEN && !result)) throw Error("Incomplete PGN");
  if (result) headers.Result = result;
  if (headers.Result && !resultToken.test(headers.Result)) throw Error("Invalid result");
  const line = extend([start], path);
  const end = line.length - 1;
  return { headers, line, ply: Math.min(end, Math.max(0, ply ?? end)) };
}

export function pathToCursor({ line, ply }: Analysis) {
  return line.slice(0, ply).map((node, index) => node.next.indexOf(line[index + 1]));
}

export function follow(game: Analysis, from: number, branch: Position): Analysis {
  return { ...game, line: extend([...game.line.slice(0, from + 1), branch]), ply: from + 1 };
}

// Replace just the affected spine; off-path branches retain their identities.
function replaceAt(line: Position[], index: number, updated: Position, length = line.length): Position[] {
  const result = line.slice(0, length);
  result[index] = updated;
  for (let i = index - 1; i >= 0; --i) {
    const next = line[i].next.slice();
    next[next.indexOf(line[i + 1])] = result[i + 1];
    result[i] = { ...line[i], next };
  }
  return result;
}

export function threefold({ line, ply }: Analysis) {
  if (ply < 8) return false;
  const fields = line[ply].fen.split(" ");
  // Ignore the move counters, but not the turn, castling or en passant rights.
  const lastIrreversible = Math.max(0, ply - Number(fields[4]));
  const key = fields.slice(0, 4).join(" ") + " ";
  let matches = 1;
  for (let i = ply - 4; i >= lastIrreversible; i -= 2) {
    if (line[i].fen.startsWith(key) && ++matches === 3) return true;
  }
  return false;
}

export function updateNote(game: Analysis, note: string) {
  const current = game.line[game.ply];
  const comment = note.trim();
  return current.comment === comment ? game : { ...game, line: replaceAt(game.line, game.ply, { ...current, comment }) };
}

function editedHeaders(headers: Analysis["headers"], line: Position[], board: Chess) {
  const ply = line.length - 1;
  const result = board.isCheckmate() ? (board.turn() === "b" ? "1-0" : "0-1")
    : board.isDraw() || threefold({ line, ply, headers }) ? "1/2-1/2" : "*";
  const updated: Analysis["headers"] = { ...headers, Result: result };
  if (headers.PlyCount !== undefined) updated.PlyCount = String(ply);
  return updated;
}

export function removeMove(game: Analysis): Analysis {
  const { line, ply } = game;
  if (!ply) return game;
  const parent = line[ply - 1];
  const next = parent.next.filter(node => node !== line[ply]);
  const prefix = replaceAt(line, ply - 1, { ...parent, next }, ply);
  const main = prefix.every((_, i) => line[i].next[0] === line[i + 1]);
  // Removing the main move can promote a complete variation, even a mate.
  const remaining = extend(prefix);
  const headers = main ? editedHeaders(game.headers, remaining, new Chess(remaining.at(-1)!.fen)) : game.headers;
  return { ...game, headers, line: remaining, ply: ply - 1 };
}

export function play(game: Analysis, moves: string[]): Analysis {
  const { ply } = game;
  if (!moves.length) return game;
  if (ply + moves.length > MAX_PLY) throw Error("Too many moves");
  let { line, headers } = game;
  const board = new Chess(line[ply].fen);
  let appending = false;
  let extendsMain = false;
  for (let i = 0; i < moves.length; i++) {
    const index = ply + i;
    const current = line[index];
    const number = board.moveNumber();
    const move = board.move(moves[i], { strict: true });
    if (!appending) {
      const existing = current.next.find(n => n.move?.san === move.san);
      if (existing) {
        if (line[index + 1] !== existing) line = extend([...line.slice(0, index + 1), existing]);
        continue;
      }
      // Detach the shared prefix once. All subsequent nodes belong to this
      // continuation, even if a later move fails and the edit is discarded.
      extendsMain = !current.next.length && line.every((p, j) => !j || line[j - 1].next[0] === p);
      line = replaceAt(line, index, { ...current, next: current.next.slice() }, index + 1);
      appending = true;
    }
    const next = child(move, number);
    line[index].next.push(next);
    line.push(next);
  }
  if (extendsMain) headers = editedHeaders(headers, line, board);
  return { ...game, headers, line, ply: ply + 1 };
}

// The forum recorder is linear. Extend the original tree rather than rebuilding
// the entire game from its main line and losing the author's variations.
export function appendMainLine(pgn: string, expectedFen: string, continuation: string[]) {
  const original = fromPgn(pgn);
  if (original.line[original.ply].fen !== expectedFen) throw Error("PGN position mismatch");
  return exportPgn(play(original, continuation));
}

export function moveLabel({ color, number, san }: PlayedMove) {
  return `${number}${color === "w" ? "." : "..."} ${san}`;
}

function setup(fen: string): Record<string, string> {
  return fen === DEFAULT_POSITION ? {} : { SetUp: "1", FEN: fen };
}

function pgnText(headers: Record<string, string>, moves: string[]) {
  const tags = Object.entries(headers).map(([k, v]) => `[${k} "${v.replace(/(["\\])/g, "\\$1")}"]`);
  moves.push(headers.Result || "*");
  return `${tags.length ? tags.join("\n") + "\n\n" : ""}${moves.join(" ")}`;
}

// Share the selected line through the cursor, never later moves, siblings or notes.
export function positionPgn({ line, ply }: Analysis) {
  const moves = line.slice(1, ply + 1).map(({ move }, i) => move!.color === "w" || i === 0 ? moveLabel(move!) : move!.san);
  return pgnText(setup(line[0].fen), moves);
}

export function exportPgn({ line, headers }: Analysis) {
  const moves: string[] = [];
  let annotations = 0;
  let variations = 0;
  let movesWritten = 0;
  let deepestBranch = 0;
  function annotate(node: Position) {
    moves.push(...node.nags);
    annotations += node.nags.length;
    if (node.comment) {
      const note = node.comment.includes("}") || node.comment.includes("\0") || node.comment.startsWith(encodedNote)
        ? encodedNote + JSON.stringify(node.comment).replaceAll("}", "\\u007d")
        : node.comment;
      moves.push(`{${note}}`);
      annotations++;
    }
  }
  function write(parent: Position, branch = 0, first = true, depth = 0) {
    const node = parent.next[branch];
    if (!node) return;
    movesWritten++;
    const move = node.move!;
    moves.push(first || move.color === "w" ? moveLabel(move) : move.san);
    annotate(node);
    if (branch === 0) {
      for (let i = 1; i < parent.next.length; i++) {
        variations++;
        moves.push("(");
        deepestBranch = Math.max(deepestBranch, depth + 1);
        write(parent, i, true, depth + 1);
        moves.push(")");
      }
    }
    write(node, 0, !branch && parent.next.length > 1, depth);
  }
  annotate(line[0]);
  write(line[0]);
  // Edited trees and escaped notes may exceed the import limits. Keep the
  // downloadable PGN, but do not hand off a board the next screen cannot open.
  const pgn = pgnText({ ...headers, ...setup(line[0].fen) }, moves);
  const tooLarge = pgn.length > MAX_PGN || movesWritten > MAX_MOVES || deepestBranch > MAX_BRANCH_DEPTH;
  return { pgn, annotations, variations, tooLarge };
}
