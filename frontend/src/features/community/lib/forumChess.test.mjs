import assert from "node:assert/strict";
import test from "node:test";
import { applyFenStringToBoard, positionsFromPgnText, readPgnRecord, variationLine } from "./forumChess.ts";
import { analysisHref } from "./forumPaper.ts";

test("analysis links keep the selected position when UTF-8 annotations make a short game too long", () => {
  const short = "1. e4 c5 {주석} 2. Nf3 *";
  const fen = positionsFromPgnText(short)[2].fen;
  const target = pgn => new URL(analysisHref(fen, pgn, 2), "https://example.org");
  assert.deepEqual(Object.fromEntries(target(short).searchParams), { fen, pgn: short, ply: "2" });
  const long = target(short.replace("주석", "가".repeat(3200)));
  assert.deepEqual(Object.fromEntries(long.searchParams), { fen });
  assert.ok(long.href.length < 8192);
});

test("a variation cannot omit a move, pass a turn or keep only its legal prefix", () => {
  const [start, afterE4, ...continuation] = positionsFromPgnText("1. e4 e5 2. Bc4 *");
  for (const bad of ["1...", "e5 2.", "e5 2. 2.Bc4", "1..e5", "--?!", "e5 --", "e5 Bc4 xxx"]) {
    assert.equal(variationLine(afterE4.fen, bad), null, bad);
  }
  for (const valid of ["e5 Bc4", "1... e5 2.Bc4?!", "e7e5 f1c4"]) {
    assert.deepEqual(variationLine(afterE4.fen, valid).slice(1), continuation, valid);
  }
  assert.deepEqual(variationLine(start.fen, "  "), []);
});

test("quoted player names and extended tags do not hide a Black-start continuation", () => {
  const start = "4k3/8/8/8/8/8/p7/4K3 b - - 0 34";
  const pgn = `[White "QA \\"king\\""]\r\n[FEN "${start}"]\r\n[Source_2 "Lab"]\r\n\r\n34... a1=N 35. Kd2 *`;
  const record = readPgnRecord(pgn);
  assert.equal(record.pgn, pgn);
  assert.equal(record.start, start);
  assert.deepEqual(record.moves, ["a2a1n", "e1d2"]);
  assert.equal(positionsFromPgnText(pgn).at(-1).fen, "4k3/8/8/8/8/8/3K4/n7 b - - 1 35");
});

test("custom lowercase tags cannot replace the actual starting board", () => {
  const start = "4k3/8/8/8/8/8/p7/4K3 b - - 0 34";
  const other = '[fen "4k3/8/8/8/8/8/5P2/4K3 w - - 0 1"]';
  const pgn = `[FEN "  ${start}  "]\n${other}\n\n34... a1=N 35. Kd2 *`;
  assert.equal(readPgnRecord(pgn).start, start);
  assert.equal(positionsFromPgnText(pgn).at(-1).san, "Kd2");
  assert.equal(readPgnRecord(`${other}\n\n1. e4 *`).san[0], "e4");
});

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
