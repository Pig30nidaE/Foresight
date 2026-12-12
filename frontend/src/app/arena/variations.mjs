import { Chess } from "chess.js";

// Bound work for streaming or unusually long provider responses.
const MAX_TEXT = 12000;
const MAX_TOKENS = 512;
const MAX_LINES = 32;
const MAX_PLIES = 32;
const numberToken = String.raw`\d+(?:\.(?:\.\.)?(?!\.)|(?=\s+(?:[KQRBN]?[a-h][1-8]|[a-h]x[a-h][1-8])(?:[+#]|\b)))`;
const square = "[a-h][1-8]";
const coordinatePair = `${square}(?:\\s+to\\s+|\\s*[-→–]\\s*)${square}`;
const pieceTo = `(?:(?:moving|move|playing|play)\\s+(?:the\\s+)?)?(?:[Bb]ishop|[Kk]night|[Rr]ook|[Qq]ueen|[Kk]ing|[Pp]awn)\\s+(?:(?:moves?|moving|retreats?)\\s+)?to\\s+${square}`;
const castle = "[Cc]astl(?:e|es|ing)\\s+(?:king|queen)[- ]?side";
const algebraic = String.raw`(?:[a-h][1-8][a-h][1-8][qrbnQRBN]?|O-O-O|O-O|0-0-0|0-0|(?:[KQRBN](?:[a-h]|[1-8]|[a-h][1-8])?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8])(?:=?[QRBN])?)[+#]?[!?]*`;
const tokenPattern = new RegExp(`(?<![\\p{L}\\p{N}_])(?:${numberToken}|(?:${coordinatePair}|${pieceTo}|${castle}|${algebraic})(?![\\p{L}\\p{N}_]))`, "gu");
const pieces = { bishop: "b", knight: "n", rook: "r", queen: "q", king: "k", pawn: "p" };

// Only these phrases explicitly assert that the next move follows the last.
const continuation = /^[ \t]*,?[ \t]*(?:(?:and[ \t]+)?then|followed[ \t]+by|(?:and[ \t]+)?(?:(white|black)[ \t]+)?(?:replies|responds|answers|plays)(?:[ \t]+with)?)[ \t]*(?:\.{3}[ \t]*)?$/i;
const negative = /\b(?:not|never|avoid|avoiding|reject|rejecting|without|instead of|rather than|against)\s+(?:(?:playing|play|moving|move|pushing|push|the move|choose|select|pick|prefer)\s+)?$/i;

function joinsContinuation(gap, turn) {
  const match = gap.match(continuation);
  return !!match && (!match[1] || match[1].toLowerCase()[0] === turn);
}

function explicitMove(chess, text) {
  const pair = text.match(/^([a-h][1-8])(?:\s+to\s+|\s*[-→–]\s*)([a-h][1-8])$/);
  if (pair) return pair[1] + pair[2];
  if (/^castl/i.test(text)) return /king[- ]?side$/i.test(text) ? "O-O" : "O-O-O";
  const pieceName = text.match(/\b(bishop|knight|rook|queen|king|pawn)\b/i);
  const piece = pieceName && pieces[pieceName[0].toLowerCase()];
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

/** Inspect public text without inferring hidden reasoning. */
export function inspectSummary(rootFen, summaries) {
  const lines = [];
  const issues = [];
  const root = new Chess(rootFen);
  let preferred;
  for (const summary of summaries.slice(0, 64)) {
    const text = summary.text.slice(0, MAX_TEXT);
    const seen = new Set();
    let chess = new Chess(rootFen);
    let moves = [], previousEnd = 0, pendingNumber = null, numberStart = null;
    let lineStart = null, lineEnd = 0, previousWasMove = false, numberBlocked = false;
    let rejectedBranch = false, tokenCount = 0, lineKind = "candidate";
    const issue = (start, end, kind, message, squares = [], move) => {
      if (issues.length < MAX_LINES) issues.push({ attempt: summary.attempt, start, end, excerpt: text.slice(start, end), kind, message, squares, move });
    };
    const flush = () => {
      if (moves.length && lines.length < MAX_LINES) {
        const key = moves.map((move) => move.uci).join(" ");
        if (!seen.has(key)) lines.push({ source: "summary", attempt: summary.attempt, moves, start: lineStart, end: lineEnd, excerpt: text.slice(lineStart, lineEnd), kind: lineKind });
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
    while (tokenCount++ < MAX_TOKENS && (match = tokenPattern.exec(text))) {
      const end = tokenPattern.lastIndex;
      const gap = text.slice(previousEnd, match.index);
      previousEnd = end;
      const token = match[0];
      const blocked = negative.test(gap);
      const alternative = previousWasMove && /^\s*(?:[,;]|or|또는)\s*$/i.test(gap);
      const joined = moves.length && joinsContinuation(gap, chess.turn());
      if (/[^\t \r]/.test(gap) && !joined) flush();
      if (/[;.!?\n]/.test(gap) || /\b(?:instead|rather|but|or)\b|대신|또는/i.test(gap)) rejectedBranch = false;
      previousWasMove = false;
      if (/^\d+(?:\.|$)/.test(token)) {
        if (pendingNumber) flush();
        const parts = token.match(/^(\d+)(\.{1,3})?$/);
        pendingNumber = { number: Number(parts[1]), turn: parts[2]?.length === 3 ? "b" : "w" };
        numberStart = match.index;
        numberBlocked = blocked;
        continue;
      }
      const start = numberStart ?? match.index;
      const quotedSquare = /^[a-h][1-8]$/.test(token) &&
        /["'“‘]/.test(text[match.index - 1] || "") && /["'”’]/.test(text[end] || "");
      let threat = /\b(?:threat(?:ens?|ening)?|facing|opponent['’]s)\s+(?:(?:a|an|the|of|with|potential|immediate|checkmate|mate|move|at|on)\s+){0,6}$/i.test(gap)
        || /상대(?:의)?\s*(?:위협|공격)\s*[:：]?\s*$/.test(gap);
      if (!threat && !moves.length && /\s+could happen\b/i.test(text.slice(end, end + 30))) {
        const fields = rootFen.split(" ");
        fields[1] = fields[1] === "w" ? "b" : "w";
        fields[3] = "-"; // En passant is available only to the actual side to move.
        const opponent = new Chess(fields.join(" "));
        threat = !!play(opponent, token) && !play(new Chess(rootFen), token);
      }
      if (blocked || numberBlocked || rejectedBranch || threat) {
        if (!rejectedBranch || blocked || numberBlocked || threat) {
          // Never promote an opponent threat or a rejected continuation to a root candidate.
          const atRoot = !moves.length && (!pendingNumber || (pendingNumber.turn === root.turn() && pendingNumber.number === root.moveNumber()));
          const notation = !threat && atRoot && !quotedSquare && explicitMove(root, token);
          const declined = notation ? play(new Chess(rootFen), notation) : null;
          if (declined?.uci === preferred) preferred = undefined;
          issue(start, end, threat ? "threat" : "rejected", threat ? "위협으로 언급된 수 또는 칸입니다." : "거부하거나 피하는 수로 언급되었습니다.", token.match(/[a-h][1-8]/g) || [], declined ?? undefined);
        }
        rejectedBranch = !threat;
        flush();
        continue;
      }
      if (quotedSquare) { flush(); continue; }
      if (/^[a-h][1-8]$/.test(token) && !pendingNumber && !moves.length && !alternative &&
          match.index > 0 && !/^\s*$/.test(text.slice(0, match.index)) &&
          !/\b(?:if|play|playing|push|pushing|choose|try|consider|considering|pick|picking|select|selecting)\s+$/i.test(gap) &&
          !/(?:선택|두어|두는|두고|수는)\s*$/.test(gap)) {
        flush();
        continue;
      }
      if (pendingNumber) {
        const fields = chess.fen().split(" ");
        if (Number(fields[5]) !== pendingNumber.number || fields[1] !== pendingNumber.turn) {
          issue(start, end, "unverified", "수순 번호 또는 차례가 현재 포지션과 일치하지 않습니다.", token.match(/[a-h][1-8]/g) || []);
          flush();
          rejectedBranch = true;
          continue;
        }
        pendingNumber = null;
      }
      const notation = explicitMove(chess, token);
      const move = notation && play(chess, notation);
      if (!move) {
        if (joined || moves.length || numberStart !== null)
          issue(start, end, "unverified", "이 포지션에서 합법적인 연속 수로 확인되지 않습니다.", token.match(/[a-h][1-8]/g) || []);
        flush();
        rejectedBranch = true;
        continue;
      }
      if (lineStart === null) {
        lineStart = start;
        const prefix = text.slice(0, lineStart).match(/\bif[ \t]+$/i);
        if (prefix) lineStart -= prefix[0].length;
        const context = text.slice(Math.max(0, lineStart - 100), lineStart);
        lineKind = prefix || /\b(?:if|suppose|assuming)\b[^.!?;]*$/i.test(context) || /(?:만약|가정)/.test(context)
          ? "hypothesis" : /\b(?:(?:i(?:'ll| will)?|decided to) (?:play|choose|select|pick|prefer)|i(?:'ve| have) chosen|my choice is)\s+(?:the move\s+)?$/i.test(context) || /(?:선택|두겠|두겠습니다)\s*[:：]?\s*$/.test(context) ? "choice" : "candidate";
        if (lineKind === "choice") preferred = move.uci;
      }
      lineEnd = end;
      numberStart = null;
      previousWasMove = true;
      moves.push(move);
      if (moves.length >= MAX_PLIES) flush();
    }
    flush();

    // Verify only direct, local claims whose subject and occupied square are explicit.
    const vacated = /\b([a-h][1-8])\s+(?:is\s+|was\s+|has\s+been\s+)?vacated\b/gi;
    while ((match = vacated.exec(text))) {
      if (root.get(match[1])) issue(match.index, vacated.lastIndex, "unverified", "현재 포지션에서 이 칸은 비어 있지 않습니다.", [match[1]]);
    }
    const knight = /\b(?:moving|move)\s+(?:the\s+)?knight\s+to\s+([a-h][1-8])([^.!?;]{0,200})/gi;
    while ((match = knight.exec(text))) {
      const from = match[1];
      const attack = /\b(?:attacks?|attacking|threatens?|threatening)\s+(?:on\s+)?(?:the\s+)?([a-h][1-8])(?:\s+(?:pawn|bishop|knight|rook|queen|king))?/gi;
      let target;
      while ((target = attack.exec(match[2]))) {
        const to = target[1];
        const dx = Math.abs(from.charCodeAt(0) - to.charCodeAt(0));
        const dy = Math.abs(Number(from[1]) - Number(to[1]));
        if (!((dx === 1 && dy === 2) || (dx === 2 && dy === 1))) {
          const start = match.index + match[0].length - match[2].length + target.index;
          issue(start, start + target[0].length, "unverified", "나이트는 해당 칸을 직접 공격하지 않습니다.", [from, to]);
        }
      }
    }
  }
  return { lines, issues, preferred };
}

/** Extract only contiguous, legal lines rooted at the position before the ply. */
export function extractSummaryLines(rootFen, summaries) {
  return inspectSummary(rootFen, summaries).lines;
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
