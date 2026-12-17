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

test("replay uses the settled clock at the selected move, never a later turn", () => {
  const attempt = event(2, "attempt", 1, { clock_ms: { white: 897000, black: 900000 } });
  const next = event(3, "turn", 2, { color: "black", clock_ms: { white: 897000, black: 900000 } });
  assert.deepEqual(clockSnapshot([turn, attempt, next], 1, start + 50000), { white: 897000, black: 900000, active: null });
  assert.deepEqual(clockSnapshot([turn, attempt, next], null, start + 50000), { white: 900000, black: 900000, active: null });
  assert.equal(clockSnapshot([event(1, "turn", 1, { color: "white" })], undefined, start), null);
});

test("a failed request stops the clock at the start of the turn until it is asked again", () => {
  const later = new Date(start + 60000).toISOString();
  const clock_ms = turn.data.clock_ms;
  const waiting = event(2, "retry", 1, { state: "waiting", color: "white", clock_ms });
  const asking = { ...event(3, "retry", 1, { state: "asking", color: "white", clock_ms }), at: later };
  assert.deepEqual(clockSnapshot([turn, waiting], undefined, start + 50000), { white: 900000, black: 900000, active: null });
  assert.deepEqual(clockSnapshot([turn, waiting, asking], undefined, start + 61000), { white: 899000, black: 900000, active: "white" });
});
