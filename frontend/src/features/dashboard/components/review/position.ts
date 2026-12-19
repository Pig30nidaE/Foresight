import { Chess } from "chess.js";
import type { AnalyzedMove, MoveTier, ReviewLine } from "@/shared/types";
import { getTimeControl, parsePgnHeader } from "../../pgn";

export type Side = AnalyzedMove["color"];
export type Grade = MoveTier | "unclassified";
export type Filter = Grade | "all";

export const gradeColors = {
  brilliant: "#d59922", great: "#254235", best: "#18715a", excellent: "#54a88a", good: "#6084ab",
  inaccuracy: "#d77b3c", mistake: "#ca4c37", miss: "#7a582f", blunder: "#813440",
  book: "#9c8cb2", forced: "#92877b", unclassified: "#737579",
} satisfies Record<Grade, string>;
export const grades = Object.keys(gradeColors) as Grade[];

export function matches(move: AnalyzedMove, filter: Filter) {
  return filter === "all" || filter === (move.tier ?? "unclassified");
}

export function notation(move: AnalyzedMove) {
  return `${move.move_number}${move.color === "white" ? "." : "..."} ${move.san}`;
}

export function bestLine(move: AnalyzedMove) {
  return move.top_moves.find((line) => line.rank === 1);
}

// Engine scores are relative to the mover. On the board and graph, positive is always White.
export function whiteShare(line: ReviewLine | null, mover: Side) {
  return line && (mover === "white" ? line.expected_score : 1 - line.expected_score);
}

export function score(line: ReviewLine | null | undefined, mover: Side = "white", digits = 2) {
  if (!line) return "—";
  const sign = mover === "white" ? 1 : -1;
  if (line.mate !== null) return `${sign * line.mate < 0 ? "−" : "+"}M${Math.abs(line.mate)}`;
  if (line.cp === null) return "—";
  const cp = sign * line.cp;
  return `${cp > 0 ? "+" : ""}${(cp / 100).toFixed(digits)}`;
}

export function squares(uci: string) {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4) };
}

export function variation(fen: string, line: ReviewLine) {
  // Only replay the selected candidate. A corrupted cached line must not
  // replace the game with a partial variation or take down the review.
  try {
    const board = new Chess(fen);
    const positions = [{ fen, san: "" }];
    for (const uci of line.pv) {
      const move = board.move({ ...squares(uci), promotion: uci[4] });
      if (move.lan !== uci) return null;
      positions.push({ fen: board.fen(), san: move.san });
    }
    return positions;
  } catch {
    // chess.js throws for invalid FENs and illegal moves.
    return null;
  }
}

function clock(total: number) {
  const hours = Math.floor(total / 3600);
  const minutes = String(Math.floor(total / 60) % 60).padStart(2, "0");
  return `${hours ? `${hours}:` : ""}${minutes}:${String(total % 60).padStart(2, "0")}`;
}

// Index main-line comments by ply, not by clock count: either side can have missing stamps.
function readClocks(pgn: string) {
  const times: string[] = [];
  let branch = 0;
  let ply = -1;
  for (const [token] of pgn.matchAll(/\[[^\n]*?\]|;[^\n]*|\{[^}]*\}|[()]|\d+\.+|[^\s(){};]+/g)) {
    if (token === "(") branch++;
    else if (token === ")") branch--;
    else if (!branch && token.startsWith("{")) {
      const time = token.match(/\[%clk\s+(\d+):(\d\d):(\d\d)(?:\.\d+)?\]/);
      if (time && ply >= 0) times[ply] = clock(+time[1] * 3600 + +time[2] * 60 + +time[3]);
    } else if (!branch && /^(?:[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8]|[O0]-[O0])/.test(token)) {
      ply++;
    }
  }
  return times;
}

type Rating = { elo: string | null; delta: number | null };
export interface MatchInfo {
  date?: string;
  white: Rating;
  black: Rating;
  control: string | null;
  initial?: string;
  clocks: string[];
}

export function matchInfo(pgn: string): MatchInfo {
  const tag = (key: string) => parsePgnHeader(pgn, key);
  const rating = (side: "White" | "Black") => {
    const value = tag(side + "Elo");
    const delta = tag(side + "RatingDiff") ?? tag(side + "EloDiff");
    return {
      elo: value && /^\d+$/.test(value) ? Number(value).toLocaleString("en-US") : null,
      delta: delta && /^[+-]?\d+$/.test(delta) ? Number(delta) : null,
    };
  };
  const base = tag("TimeControl")?.match(/^(\d+)(?:\+\d+)?$/);
  const date = tag("UTCDate") ?? tag("Date");
  return {
    date: date?.match(/^\d{4}\.(\d\d\.\d\d)$/)?.[1],
    white: rating("White"), black: rating("Black"),
    control: getTimeControl(pgn), initial: base ? clock(+base[1]) : undefined,
    clocks: readClocks(pgn),
  };
}
