import { test } from "node:test";
import assert from "node:assert/strict";
import { activeMatchPages, matchOptions, modelRecords } from "./selectors.ts";

const playing = id => ({ id, status: "running" });
const queued = id => ({ id, status: "queued" });

test("records separate participation from scored games across both colors and benchmarks", () => {
  const game = { white: "A", black: "B", status: "completed", result: "1-0", benchmark: "timed" };
  const rows = modelRecords([
    game, { ...game, white: "B", black: "A", result: "0-1" },
    { ...game, result: "1/2-1/2" }, { ...game, mode: "position" },
    { ...game, status: "interrupted" }, { ...game, status: "limit" },
    { ...game, status: "running" }, { ...game, status: "queued" },
    { ...game, black: "A" }, { ...game, benchmark: "strength", result: "0-1" },
  ]);
  assert.deepEqual(rows.map(({ model, games, wins, draws, losses }) => [model, games, wins, draws, losses]), [
    ["A", 8, 2, 1, 0], ["A", 1, 0, 0, 1], ["B", 7, 0, 1, 2], ["B", 1, 1, 0, 0],
  ]);
});

test("inserting a match while paging does not duplicate a game or hide the final page", async () => {
  const pages = new Map([
    [0, { matches: [playing(1), queued(2)], has_more: true }],
    [2, { matches: [playing(2), queued(3)], has_more: true }],
    [4, { matches: [queued(4)], has_more: false }],
  ]);
  const active = await activeMatchPages(offset => pages.get(offset));
  const finished = { id: 5, status: "completed" };
  assert.deepEqual(matchOptions(active.matches, [queued(2), finished]),
    [playing(1), playing(2), queued(3), queued(4), finished]);
});

test("an empty or repeating page stops live paging without losing previous options", async () => {
  for (const repeated of [[], [playing(1), queued(2)]]) {
    const pages = [[playing(1), queued(2)], repeated];
    const result = await activeMatchPages(() => ({ matches: pages.shift(), has_more: true }));
    assert.deepEqual(result, { matches: [playing(1), queued(2)], has_more: false });
  }
});

test("an interrupted refresh does not publish a partial list", async () => {
  await assert.rejects(activeMatchPages(async offset => {
    if (offset) throw new DOMException("navigation", "AbortError");
    return { matches: [playing(1)], has_more: true };
  }), { name: "AbortError" });
});
