import test from "node:test";
import assert from "node:assert/strict";
import { missed, weekSummary } from "./history.ts";

test("review prioritizes the latest attempt and excludes deleted personal games", () => {
  const history = [
    { id: "custom:lost", result: "miss" }, { id: "lesson:removed", result: "assisted" },
    { id: "mine:deleted:1", result: "miss" }, { id: "mate", result: "solved" },
    { id: "fork", result: "assisted" }, { id: "mine:active:3", result: "revealed" },
    { id: "mate", result: "miss" }, { id: "fork", result: "solved" },
  ];
  const available = id => id === "fork" || id === "mate";
  assert.deepEqual(missed(history, new Map([["mine:active:3", {}]]), available), ["fork", "mine:active:3"]);
});

test("the practice week starts on local Monday and a previous day's solve is not today's", () => {
  const monday = new Date(2026, 11, 14).getTime();
  const sunday = new Date(2026, 11, 20);
  const tomorrow = new Date(2026, 11, 21).getTime();
  const solve = at => ({ id: "daily", result: "solved", at });
  const attempts = [solve(tomorrow), { ...solve(sunday.getTime()), result: "assisted" }, solve(monday), solve(monday - 1)];
  assert.deepEqual(weekSummary(attempts, sunday, "daily"), { total: 2, correct: 1, todayDone: false, tomorrow });
  assert.equal(weekSummary([solve(sunday.getTime())], sunday, "daily").todayDone, true);
});
