import { Chess } from "chess.js";

const material = { p: 1, n: 3, b: 3, r: 5, q: 9 };
const captureOrder = "pnbrq";
const byCaptureOrder = (a, b) => captureOrder.indexOf(a) - captureOrder.indexOf(b);

export function replayGame(startFen, opening, events, labels = [], draw, openingPly = 0) {
  const game = new Chess(startFen);
  const moves = [];
  const positions = [game.fen()];
  const openings = [labels[0] ?? null];
  const rows = [];
  function play(uci, ply, label, data) {
    const number = game.moveNumber();
    const move = game.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    const color = move.color === "w" ? "white" : "black";
    const index = moves.length;
    const entry = { san: move.san, uci, ply, plan: data?.plan, color, captured: move.captured,
      duration: data?.forced ? 0 : data?.provider_ms ?? data?.move_ms,
      notation: `${number}${color === "white" ? "." : "..."}`, index };
    let row = rows.at(-1);
    if (!row || row.number !== number) {
      row = { number };
      rows.push(row);
    }
    row[color] = entry;
    moves.push(entry);
    positions.push(game.fen());
    openings.push(label ?? openings.at(-1));
  }
  // Legacy and manually entered moves are starting history, not streamed book moves.
  const count = draw?.line ? openingPly : opening.length;
  for (let i = 0; i < count; i++) play(opening[i], null, labels[i + 1]);
  if (draw && count === opening.length) openings[count] = draw.line ?? draw;
  for (const event of events) play(event.data.uci, event.ply, event.opening, event.data);
  return { positions, openings, moves, rows: rows.reverse() };
}

// null follows the live game; a numeric index freezes that exact position.
export function seekByKey(key, index, last) {
  switch (key) {
    case "ArrowLeft": return last ? Math.max(0, index - 1) : null;
    case "ArrowRight": return index + 1 >= last ? null : index + 1;
    case "ArrowUp": return last ? 0 : null;
    case "ArrowDown": return null;
  }
}

export function formatMoveTime(ms) {
  if (ms == null) return "";
  if (ms === 0) return "0초";
  if (ms < 100) return "<0.1초";
  if (ms < 59950) return `${(ms / 1000).toFixed(1)}초`;
  const seconds = Math.round(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// Same aggregation as the comparison view: one final, scored decision per ply.
export function accuracyBySide(moves, reviews, forced) {
  const total = { white: 0, black: 0 };
  const count = { white: 0, black: 0 };
  for (const { ply, color } of moves) {
    if (ply === null || forced.has(ply)) continue;
    const review = reviews.get(ply);
    if (review?.stage !== "final" || review.forced || review.grade === "TH" || review.grade === "TF") continue;
    const score = review.accuracy;
    if (!Number.isFinite(score) || score < 0 || score > 100) continue;
    total[color] += score;
    count[color]++;
  }
  return {
    white: count.white ? (total.white / count.white).toFixed(1) : null,
    black: count.black ? (total.black / count.black).toFixed(1) : null,
  };
}

export function materialAt(replay, index) {
  const captured = { white: [], black: [] };
  for (let i = 0; i < index; i++) {
    const move = replay.moves[i];
    if (move.captured) captured[move.color].push(move.captured);
  }
  captured.white.sort(byCaptureOrder);
  captured.black.sort(byCaptureOrder);
  let whiteScore = 0;
  for (const piece of replay.positions[index].split(" ", 1)[0]) {
    const lower = piece.toLowerCase();
    const value = material[lower] ?? 0;
    whiteScore += piece === lower ? -value : value;
  }
  return { captured, whiteScore };
}
