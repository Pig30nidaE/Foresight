import test from "node:test";
import assert from "node:assert/strict";
import { readProgress } from "./practiceState.ts";
import { missed, noDrills, weekSummary } from "./puzzles/history.ts";

const now = new Date(2026, 11, 19, 12).getTime();
const load = value => readProgress(JSON.stringify(value), [2, 3, 5], now);

test("a broken entry cannot erase valid attempts or make history dates unrenderable", () => {
  const miss = { id: "legal", at: now, result: "miss" };
  const solved = { ...miss, at: now + 1, result: "solved" };
  const { attempts } = load({ attempts: [
    solved, null, { ...miss, id: 2 }, { ...miss, at: Number.MAX_SAFE_INTEGER },
    { ...miss, result: "not-played" }, miss,
  ] });
  assert.deepEqual(attempts, [solved, miss]);
  assert.deepEqual(missed(attempts, noDrills, id => id === "legal"), []);
  const week = weekSummary(attempts, new Date(now), "legal");
  assert.deepEqual([week.total, week.correct, week.todayDone], [2, 1, true]);
});

test("a shortened lesson keeps earned steps and discards only invalid puzzle data", () => {
  const puzzle = { fen: "4k3/8/8/8/8/8/8/R3K3 w - - 0 1", solution: "a1a8" };
  const result = load({
    lastLesson: 42, lessons: { 1: { step: 9, done: [1, -1, 1, 5] }, 2: { step: 2, done: null }, 4: { step: 0, done: [] } },
    attempts: null, custom: { "custom:broken": { fen: null }, "custom:kept": puzzle }, best: 7,
  });
  assert.ok(result.lastLesson >= 1 && result.lastLesson <= 3);
  assert.deepEqual(result.lessons, { 1: { step: 0, done: [1] }, 2: { step: 2, done: [] } });
  assert.deepEqual(result.custom, { "custom:kept": puzzle });
  assert.deepEqual(result.attempts, []);
  assert.equal(result.best, 7);
});

test("timed play can resume at the last result but not past its deck, score or duration", () => {
  const timed = { ids: ["legal"], cursor: 1, score: 1, deadline: now + 9000, lastResult: "solved" };
  assert.deepEqual(load({ timed }).timed, timed);
  assert.equal(load({ timed, best: -2 }).best, 1);
  for (const change of [{ ids: null }, { ids: [null] }, { score: 2 }, { cursor: 2 }, { cursor: -1 }, { deadline: now + 180001 }]) {
    const progress = load({ timed: { ...timed, ...change }, best: 4 });
    assert.equal(progress.timed, undefined);
    assert.equal(progress.best, 4);
  }
});
