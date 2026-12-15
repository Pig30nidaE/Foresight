import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_POSITION } from "chess.js";
import { accuracyBySide, formatMoveTime, materialAt, replayGame, seekByKey } from "./replay.mjs";

test("accuracy follows actual sides from a black-to-move position, never previews, forced or ungraded plies", () => {
  const game = replayGame(DEFAULT_POSITION, ["e2e4"], ["c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6"]
    .map((uci, index) => accepted(uci, index + 1)));
  const scores = new Map([100, 74, 0, 100, 90, null, 90].map((accuracy, i) => [i + 1, { stage: "final", accuracy }]));
  scores.get(2).stage = "preview";
  scores.get(5).forced = true;
  scores.get(7).grade = "TH";
  const forced = new Set([4]);
  assert.deepEqual(accuracyBySide(game.moves, scores, forced), { white: null, black: "50.0" });
  scores.set(2, { stage: "final", accuracy: 84.5 });
  assert.deepEqual(accuracyBySide(game.moves, scores, forced), { white: "84.5", black: "50.0" });
});

test("arrows step by one ply, clamp at the opening and resume live at the end", () => {
  assert.equal(seekByKey("ArrowUp", 7, 9), 0);
  assert.equal(seekByKey("ArrowLeft", 0, 9), 0);
  assert.equal(seekByKey("ArrowRight", 0, 9), 1);
  assert.equal(seekByKey("ArrowLeft", 9, 9), 8);
  assert.equal(seekByKey("ArrowRight", 8, 9), null);
  assert.equal(seekByKey("ArrowRight", 9, 9), null);
  assert.equal(seekByKey("ArrowDown", 3, 9), null);
  assert.equal(seekByKey("ArrowLeft", 0, 0), null);
  assert.equal(seekByKey("Tab", 4, 9), undefined);
});

function accepted(uci, ply, plan) {
  return { data: { uci, plan }, ply };
}

test("opening follows the viewed position, retains the last known variation and respects the drawn opening", () => {
  const sicilian = { eco: "B20", name: "Sicilian Defense" };
  const najdorf = { eco: "B90", name: "Sicilian Defense: Najdorf Variation" };
  const moves = ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3"];
  const game = replayGame(DEFAULT_POSITION, moves, [
    { ...accepted("a7a6", 1), opening: najdorf }, accepted("f1e2", 2),
  ], [null, null, sicilian], { eco: "B80", name: "Drawn line" });
  assert.equal(game.openings[1], null);
  assert.equal(game.openings[7].eco, "B20");
  assert.equal(game.openings[9].name, "Drawn line");
  assert.equal(game.openings[10].eco, "B90");
  assert.equal(game.openings[11].eco, "B90");
});

test("streamed opening starts on the full board, hides future plies and hands off once", () => {
  const opening = ["e2e4", "c7c5", "g1f3", "d7d6"];
  const draw = { name: "Sicilian Defense", eco: "B20", line: { name: "Modern Variations", eco: "B50" } };
  const labels = [null, null, { name: draw.name, eco: draw.eco }];
  const initial = replayGame(DEFAULT_POSITION, opening, [], labels, draw);
  assert.deepEqual(initial.positions, [DEFAULT_POSITION]);
  assert.deepEqual(initial.rows, []);
  const partial = replayGame(DEFAULT_POSITION, opening, [], labels, draw, 3);
  assert.deepEqual(partial.moves.map(move => move.san), ["e4", "c5", "Nf3"]);
  assert.equal(partial.openings.at(-1).eco, "B20");
  const game = replayGame(DEFAULT_POSITION, opening, [accepted("d2d4", 1)], labels, draw, 4);
  assert.equal(game.openings.at(-1).eco, "B50");
  assert.deepEqual(game.moves.map(move => move.ply), [null, null, null, null, 1]);
  assert.equal(game.rows[0].white.san, "d4");
  assert.equal(game.rows[0].number, 3);
});

test("move times use the actor's charged time and distinguish forced, missing and preset moves", () => {
  const game = replayGame(DEFAULT_POSITION, ["e2e4"], [
    { ply: 1, data: { uci: "c7c5", provider_ms: 3343, move_ms: 16500 } },
    { ply: 2, data: { uci: "g1f3", forced: true, move_ms: 10 } },
    accepted("d7d6", 3),
  ]);
  assert.deepEqual(game.moves.map(m => formatMoveTime(m.duration)), ["", "3.3초", "0초", ""]);
  assert.equal(formatMoveTime(70), "<0.1초");
  assert.equal(formatMoveTime(59960), "1:00");
  assert.equal(formatMoveTime(123456), "2:03");
});

test("replaying past en passant and recapture shows only captures through the selected ply", () => {
  const opening = ["e2e4", "a7a6", "e4e5", "d7d5"];
  const replay = replayGame(DEFAULT_POSITION, opening, [accepted("e5d6", 1, "Control e7"), accepted("d8d6", 2, null)]);
  assert.deepEqual(materialAt(replay, 4), { captured: { white: [], black: [] }, whiteScore: 0 });
  assert.deepEqual(materialAt(replay, 5), { captured: { white: ["p"], black: [] }, whiteScore: 1 });
  assert.deepEqual(materialAt(replay, 6), { captured: { white: ["p"], black: ["p"] }, whiteScore: 0 });
  assert.equal(replay.rows[0].white.plan, "Control e7");
  assert.equal(replay.rows[0].black.plan, null);
});

test("custom positions do not invent captures and promotion updates the material score", () => {
  const replay = replayGame("1r2k3/P7/8/8/8/8/8/4K3 w - - 0 23", [], [accepted("a7b8q", 1)]);
  assert.deepEqual(materialAt(replay, 0), { captured: { white: [], black: [] }, whiteScore: -4 });
  assert.deepEqual(materialAt(replay, 1), { captured: { white: ["r"], black: [] }, whiteScore: 9 });
  assert.equal(replay.rows[0].white.notation, "23.");
});

test("captured pieces retain pawn to queen order with duplicates at each replay position", () => {
  const moves = ["a1a2", "h8g8", "a2a3", "g8h8", "a3a4", "h8g8", "a4a5", "g8h8", "a5a6", "h8g8", "a6a7"];
  const replay = replayGame("7k/p7/p7/n7/r7/b7/q7/R6K w - - 0 1", [], moves.map((uci, i) => accepted(uci, i + 1)));
  assert.deepEqual(materialAt(replay, 11).captured.white, ["p", "p", "n", "b", "r", "q"]);
  assert.deepEqual(materialAt(replay, 7).captured.white, ["n", "b", "r", "q"]);
  assert.deepEqual(materialAt(replay, 1).captured.white, ["q"]);
});
