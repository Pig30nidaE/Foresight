import { Chess } from "chess.js";

// Bound work for streaming or unusually long provider responses.
const MAX_TEXT = 12000;
const MAX_TOKENS = 512;
const MAX_LINES = 32;
const MAX_PLIES = 32;
const numberToken = String.raw`\d+\.(?:\.\.)?(?!\.)`;
const square = "[a-h][1-8]";
const coordinatePair = `${square}(?:\\s+to\\s+|\\s*[-→–]\\s*)${square}`;
const pieceTo = `(?:[Bb]ishop|[Kk]night|[Rr]ook|[Qq]ueen|[Kk]ing|[Pp]awn)\\s+(?:(?:moves?|moving|retreats?)\\s+)?to\\s+${square}`;
const castle = "[Cc]astl(?:e|es|ing)\\s+(?:king|queen)[- ]?side";
const algebraic = String.raw`(?:[a-h][1-8][a-h][1-8][qrbnQRBN]?|O-O-O|O-O|0-0-0|0-0|(?:[KQRBN](?:[a-h]|[1-8]|[a-h][1-8])?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8])(?:=?[QRBN])?)[+#]?[!?]*`;
const tokenPattern = new RegExp(`(?<![\\p{L}\\p{N}_])(?:${numberToken}|(?:${coordinatePair}|${pieceTo}|${castle}|${algebraic})(?![\\p{L}\\p{N}_]))`, "gu");
const pieces = { bishop: "b", knight: "n", rook: "r", queen: "q", king: "k", pawn: "p" };

// Only these phrases explicitly assert that the next move follows the last.
const continuation = /^[ \t]*,?[ \t]*(?:(?:and[ \t]+)?then|followed[ \t]+by|(?:and[ \t]+)?(?:(white|black)[ \t]+)?(?:replies|responds|answers|plays)(?:[ \t]+with)?)[ \t]*(?:\.{3}[ \t]*)?$/i;
const negative = /\b(?:not|never|avoid|avoiding|reject|rejecting|without|instead of|rather than|against)\s+(?:(?:playing|play|moving|move|pushing|push|the move)\s+)?$/i;

function joinsContinuation(gap, turn) {
  const match = gap.match(continuation);
  return !!match && (!match[1] || match[1].toLowerCase()[0] === turn);
}

function explicitMove(chess, text) {
  const pair = text.match(/^([a-h][1-8])(?:\s+to\s+|\s*[-→–]\s*)([a-h][1-8])$/);
  if (pair) return pair[1] + pair[2];
  if (/^castl/i.test(text)) return /king[- ]?side$/i.test(text) ? "O-O" : "O-O-O";
  const piece = pieces[text.split(" ", 1)[0].toLowerCase()];
  if (!piece) return text;
  const target = text.slice(-2);
  const moves = chess.moves({ piece, verbose: true }).filter((move) => move.to === target);
  return moves.length === 1 ? moves[0].san : null;
}

function play(chess, notation) {
  const clean = notation.replace(/[!?]+$/, "").replace(/0/g, "O");
  const uci = /^[a-h][1-8][a-h][1-8][qrbn]?$/i.test(clean);
  let move;
  try {
    move = uci
      ? chess.move({ from: clean.slice(0, 2), to: clean.slice(2, 4), promotion: clean[4]?.toLowerCase() })
      : chess.move(clean, { strict: true });
  } catch {
    return null;
  }
  const san = /[+#]$/.test(clean) ? move.san : move.san.replace(/[+#]$/, "");
  if (!uci && clean !== san) { chess.undo(); return null; }
  return { san: move.san, uci: move.lan, from: move.from, to: move.to, fen: move.after };
}

/** Extract only contiguous, legal lines rooted at the position before the ply. */
export function extractSummaryLines(rootFen, summaries) {
  const lines = [];
  for (const summary of summaries.slice(0, 64)) {
    if (lines.length >= MAX_LINES) break;
    const seen = new Set();
    const text = summary.text.slice(0, MAX_TEXT);
    let chess = new Chess(rootFen);
    let moves = [];
    let previousEnd = 0;
    let pendingNumber = null;
    let tokenCount = 0;
    let previousWasMove = false;
    let lineStart = null;
    let lineEnd = 0;
    let numberStart = null;
    let numberBlocked = false;
    const flush = () => {
      if (moves.length && lines.length < MAX_LINES) {
        const key = moves.map((move) => move.uci).join(" ");
        if (!seen.has(key)) lines.push({ source: "summary", attempt: summary.attempt, moves, excerpt: text.slice(lineStart, lineEnd) });
        seen.add(key);
      }
      chess = new Chess(rootFen);
      moves = [];
      pendingNumber = null;
      lineStart = null;
      numberStart = null;
      numberBlocked = false;
    };
    tokenPattern.lastIndex = 0;
    let match;
    while (tokenCount++ < MAX_TOKENS && lines.length < MAX_LINES && (match = tokenPattern.exec(text))) {
      const gap = text.slice(previousEnd, match.index);
      previousEnd = tokenPattern.lastIndex;
      const token = match[0];
      const blocked = negative.test(gap);
      const isAlternative = previousWasMove && /^\s*(?:[,;]|or|또는)\s*$/i.test(gap);
      // Join prose only when it explicitly describes the next move.
      if (/[^\t \r]/.test(gap) && !(moves.length && joinsContinuation(gap, chess.turn()))) flush();
      previousWasMove = false;
      if (/^\d+\./.test(token)) {
        if (pendingNumber) flush();
        const parts = token.match(/^(\d+)(\.{1,3})$/);
        pendingNumber = { number: Number(parts[1]), turn: parts[2].length === 3 ? "b" : "w" };
        numberStart = match.index;
        numberBlocked = blocked;
        continue;
      }
      // A square in prose is not necessarily a pawn move (e.g. "bishop on
      // a4", "move to b3"). Require notation context or an explicit move verb.
      const quotedSquare = /^[a-h][1-8]$/.test(token) &&
        /["'“‘]/.test(text[match.index - 1] || "") && /["'”’]/.test(text[tokenPattern.lastIndex] || "");
      if (blocked || numberBlocked || quotedSquare) {
        flush();
        continue;
      }
      if (/^[a-h][1-8]$/.test(token) && !pendingNumber && !moves.length && !isAlternative &&
          match.index > 0 && !/^\s*$/.test(text.slice(0, match.index)) &&
          !/\b(?:if|play|playing|push|pushing|choose|try|consider|considering)\s+$/i.test(gap)) {
        flush();
        continue;
      }
      if (pendingNumber) {
        const fields = chess.fen().split(" ");
        if (Number(fields[5]) !== pendingNumber.number || fields[1] !== pendingNumber.turn) {
          flush();
          continue;
        }
        pendingNumber = null;
      }
      const notation = explicitMove(chess, token);
      const move = notation && play(chess, notation);
      if (!move) {
        flush();
        continue;
      }
      if (lineStart === null) {
        lineStart = numberStart ?? match.index;
        const prefix = text.slice(0, lineStart).match(/\bif[ \t]+$/i);
        if (prefix) lineStart -= prefix[0].length;
      }
      lineEnd = tokenPattern.lastIndex;
      numberStart = null;
      previousWasMove = true;
      moves.push(move);
      if (moves.length >= MAX_PLIES) flush();
    }
    flush();
  }
  return lines;
}

/** Validate a separate engine or played line from the same pre-move root. */
export function validateVariation(rootFen, notation) {
  const chess = new Chess(rootFen);
  const moves = [];
  for (const token of notation.slice(0, MAX_PLIES)) {
    const move = play(chess, token);
    if (!move) break;
    moves.push(move);
  }
  return moves;
}
