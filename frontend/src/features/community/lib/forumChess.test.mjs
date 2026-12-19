import assert from "node:assert/strict";
import test from "node:test";
import { applyFenStringToBoard, positionsFromPgnText, readPgnRecord } from "./forumChess.ts";

test("escaped PGN lines are retained on edit and ignored during main-line replay", () => {
  const pgn = '% Export\n[Event "Study"]\n\n1.e4 {note\n% still a comment}\n% ignored\n1... c5 *';
  const record = readPgnRecord(pgn);
  assert.equal(record.pgn, pgn);
  assert.deepEqual(record.moves, ["e2e4", "c7c5"]);
  const positions = positionsFromPgnText(pgn);
  assert.equal(positions.at(-1).fen, record.fen);
  assert.deepEqual(positions.map(p => p.san), ["", "e4", "c5"]);
});

test("pasting broken FEN cannot turn the current diagram into another position", () => {
  for (const fen of [
    "not a fen", "7/8/8/8/8/8/8/8 w - - 0 1", "8/8/8/8/8/8/8/KK6 w - - 0 1",
    "8/8/8/8/8/8/8/8 x - - 0 1", "8/8/8/8/8/8/8/8 w KK - 0 1", "8/8/8/8/8/8/8/8 w - a3 0 1",
    "8/8/8/8/8/8/8/8 b - - 0 0", "8/8/8/8/8/8/8/8 w - - 1x 2", "8/8/8/8/8/8/8/8 w - - 0 1 2",
  ]) assert.equal(applyFenStringToBoard(fen), null, fen);
});

test("the diagram editor accepts missing kings and preserves a legal en passant capture", () => {
  assert.equal(applyFenStringToBoard("8/8/8/8/8/8/8/8 w"), "8/8/8/8/8/8/8/8 w - - 0 1");
  for (const fen of ["8/8/8/3k4/8/8/8/8 b - - 0 5", "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 27"]) {
    assert.equal(applyFenStringToBoard(`  ${fen}\n`), fen);
  }
});
