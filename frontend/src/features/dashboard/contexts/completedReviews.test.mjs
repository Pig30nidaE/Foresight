import assert from "node:assert/strict";
import { test } from "node:test";
import { readCompletedReviews, reviewId, writeCompletedReviews } from "./completedReviews.ts";

function game(gameId) {
  return {
    id: reviewId("lichess", gameId, 12), platform: "lichess", gameId, pgn: "1. e4 *", depth: 12,
    label: gameId, reviewProof: "transient-proof",
    result: {
      game_id: gameId, depth: 12, phase: "refining",
      white_analysis: { total_moves: 1, analyzed_moves: [{ san: "e4" }] },
      black_analysis: { total_moves: 0, analyzed_moves: [] },
    },
  };
}

function browser(t, capacity) {
  const data = new Map();
  globalThis.window = { localStorage: {
    getItem: key => data.get(key) ?? null,
    setItem(key, value) {
      if (value.length > capacity) throw new DOMException("full", "QuotaExceededError");
      data.set(key, value);
    },
    removeItem: key => data.delete(key),
  } };
  t.after(() => { delete globalThis.window; });
  return data;
}

test("a full cache restores the newest complete game without storing its proof or evicting the live queue", t => {
  const newest = game("new");
  const data = browser(t, JSON.stringify([newest]).length);
  const live = [game("old"), newest];
  writeCompletedReviews("owner", live.values());
  assert.doesNotMatch(data.get("owner"), /transient-proof/);
  const saved = readCompletedReviews("owner");
  assert.deepEqual([...saved.keys()], [newest.id]);
  assert.equal(saved.get(newest.id).progress, 1);
  assert.equal(live[0].gameId, "old");
});

test("an oversized replacement cannot resurrect a deleted game or clear another account", t => {
  const data = browser(t, 20);
  data.set("owner", JSON.stringify([game("deleted")]));
  data.set("other", JSON.stringify([game("other")]));
  writeCompletedReviews("owner", [game("long")]);
  assert.equal(readCompletedReviews("owner").size, 0);
  assert.ok(readCompletedReviews("other").has(game("other").id));
});

test("a malformed, incomplete or mismatched review does not block a later intact one", t => {
  const data = browser(t, 10000);
  const incomplete = game("incomplete");
  incomplete.result.white_analysis.analyzed_moves = [];
  const mismatched = game("mismatch");
  mismatched.result.game_id = "other";
  const intact = game("intact");
  data.set("owner", JSON.stringify([null, { ...game("missing"), result: { phase: "refining", depth: 12, game_id: "missing" } }, incomplete, mismatched, intact]));
  const saved = readCompletedReviews("owner");
  assert.deepEqual([...saved.keys()], [intact.id]);
  assert.equal(saved.get(intact.id).reviewProof, undefined);
});
