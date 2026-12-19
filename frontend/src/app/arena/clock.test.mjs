import test from "node:test";
import assert from "node:assert/strict";
import { clockSnapshot, formatClock } from "./clock.mjs";

const at = "2026-01-01T00:00:00Z";
const start = Date.parse(at);
const event = (seq, type, ply, data = {}) => ({ seq, type, ply, at, data });
const turn = event(1, "turn", 1, { color: "white", clock_ms: { white: 900000, black: 900000 } });

test("only the requesting side counts down, clamped at zero", () => {
  assert.deepEqual(clockSnapshot([turn], undefined, start + 1250), { white: 898750, black: 900000, active: "white" });
  assert.equal(clockSnapshot([turn], undefined, start + 1000000).white, 0);
  assert.equal(formatClock(1), "0:01");
});

test("attempts and finishes stop the clock at the recorded values", () => {
  const attempt = event(2, "attempt", 1, { clock_ms: { white: 897000, black: 900000 } });
  const finish = event(3, "finished", 0, { clock_ms: { white: 0, black: 900000 } });
  assert.deepEqual(clockSnapshot([turn, attempt], undefined, start + 50000), { white: 897000, black: 900000, active: null });
  assert.deepEqual(clockSnapshot([turn, attempt, finish], undefined, start + 50000), { white: 0, black: 900000, active: null });
  assert.equal(clockSnapshot([turn, event(2, "finished", 0)], undefined, start + 50000).active, null);
});

test("an incomplete snapshot cannot replace a clock; a move or attempt still stops it", () => {
  const events = [turn, event(2, "summary", 1, { clock_ms: { white: 5 } })];
  assert.equal(clockSnapshot(events, undefined, start + 3000).white, 897000);
  for (const type of ["move", "attempt"]) {
    const stopped = [...events, event(3, type, 1, { clock_ms: { black: 1 } })];
    assert.deepEqual(clockSnapshot(stopped, undefined, start + 3000), { ...turn.data.clock_ms, active: null });
    assert.deepEqual(clockSnapshot(stopped, 1, start + 3000), { ...turn.data.clock_ms, active: null });
  }
});

test("replay retains the initial clock when a game finishes without a provider turn", () => {
  const forced = event(1, "move", 1, { forced: true });
  const finish = event(2, "finished", 1, { clock_ms: { white: 900000, black: 900000 } });
  for (const selected of [null, 0, 1]) {
    assert.deepEqual(clockSnapshot([forced, finish], selected, start), {
      white: 900000, black: 900000, active: null,
    });
  }
});

test("replay uses the settled clock at the selected move, never a later turn", () => {
  const attempt = event(2, "attempt", 1, { clock_ms: { white: 897000, black: 900000 } });
  const next = event(3, "turn", 2, { color: "black", clock_ms: { white: 897000, black: 900000 } });
  assert.deepEqual(clockSnapshot([turn, attempt, next], 1, start + 50000), { white: 897000, black: 900000, active: null });
  assert.deepEqual(clockSnapshot([turn, attempt, next], null, start + 50000), { white: 900000, black: 900000, active: null });
  assert.equal(clockSnapshot([event(1, "turn", 1, { color: "white" })], undefined, start), null);
});
