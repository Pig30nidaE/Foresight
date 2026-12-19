import assert from "node:assert/strict";
import { test } from "node:test";
import { ReviewProgress } from "./reviewProgress.ts";

const request = { gameId: "black-start", depth: 12 };
const init = { type: "init", white_player: "A", black_player: "B", depth: 12, preview_depth: 8, total_moves: 2 };
const preview = { type: "phase", phase: "preview", depth: 8 };
const refining = { type: "phase", phase: "refining", depth: 12 };
const black = { type: "move", data: { color: "black", halfmove: 0, san: "e5" } };
const white = { type: "move", data: { color: "white", halfmove: 1, san: "Nf3" } };
const complete = { type: "complete", depth: 12, game_id: request.gameId,
  white: { username: "A", total_moves: 1 }, black: { username: "B", total_moves: 1 } };
const firstPass = { ...complete, type: "preview_complete", depth: 8 };

function run(...events) {
  const review = new ReviewProgress();
  return events.map(event => review.accept(event, request));
}

test("cached and two-pass reviews preserve Black's first ply without overwriting the preview", () => {
  const improved = { ...white, data: { ...white.data, tier: "great" } };
  const cached = run(init, refining, black, improved, complete).at(-1);
  const live = run(init, preview, black, white, firstPass, refining, black, improved, complete);
  assert.equal(live[4].result.white_analysis.analyzed_moves[0].tier, undefined);
  assert.equal(live[4].result.phase, "preview");
  assert.equal(live[6].progress, 1);
  assert.deepEqual(live.at(-1), cached);
  assert.equal(cached.result.black_analysis.analyzed_moves[0].san, "e5");
  assert.equal(cached.result.white_analysis.analyzed_moves[0].tier, "great");
  assert.equal(cached.status, "complete");
});

test("repeated, skipped, unexpected or out-of-range plies cannot become a completed review", () => {
  for (const invalid of [white, { type: "move", data: null }, { type: "move", data: { color: "black", halfmove: 0.5 } },
    { type: "move", data: { color: "unknown", halfmove: 0 } }]) {
    assert.throws(() => run(init, refining, invalid), /move/);
  }
  assert.throws(() => run(init, refining, black, black, white, complete), /move/);
  assert.throws(() => run(init, refining, black, complete), /Incomplete/);
  assert.throws(() => run(init, refining, black, white, { ...black, data: { ...black.data, halfmove: 2 } }), /move/);
});

test("phase transitions cannot mix previews, games, players or review depths", () => {
  for (const total_moves of [null, 0, 0.5, 601, "2"]) assert.throws(() => run({ ...init, total_moves }), /metadata/);
  for (const events of [[refining], [init, init], [init, preview, refining], [init, { ...preview, depth: 12 }],
    [init, preview, black, white, firstPass, firstPass], [init, preview, black, white, firstPass, preview],
    [init, refining, black, white, firstPass]]) assert.throws(() => run(...events), /review/);
  for (const change of [{ game_id: "other" }, { depth: 18 }, { white: { username: "Other", total_moves: 1 } }]) {
    assert.throws(() => run(init, refining, black, white, { ...complete, ...change }), /review/);
  }
});
