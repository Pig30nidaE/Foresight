import assert from "node:assert/strict";
import test from "node:test";
import { Chess } from "chess.js";
import { chessComUrl, lichessUrl, matchPgn } from "./pgn.mjs";

const START = new Chess().fen();
const match = { start_fen: START, moves: ["e2e4", "e7e5"], white: "a", black: "b", events: [
  { type: "turn", at: "2026-12-15T10:00:00Z", data: {} },
  { type: "move", data: { uci: "g1f3" } },
  { type: "finished", data: { result: "1-0", reason: "resignation" } }] };

test("includes the opening, the moves and the result", () => {
  const pgn = matchPgn(match);
  const replay = new Chess();
  replay.loadPgn(pgn);
  assert.deepEqual(replay.history(), ["e4", "e5", "Nf3"]);
  assert.match(pgn, /\[Result "1-0"\]/);
  assert.match(pgn, /1-0\s*$/);
});

test("an unfinished match has no result", () => {
  assert.match(matchPgn({ ...match, events: match.events.slice(0, 2) }), /\[Result "\*"\]/);
});

test("links carry the whole position", () => {
  assert.equal(new URL(chessComUrl(START)).searchParams.get("fen"), START);
  assert.ok(!lichessUrl(START).includes(" "));
});
