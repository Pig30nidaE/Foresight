import { test } from "node:test";
import assert from "node:assert/strict";
import { receive, reveal, landed } from "./presentation.mjs";

const empty = { events: [], played: [], buffer: [], moving: null, motion: null };
const turn = { type: "turn", ply: 1 };
const summary = { type: "summary", ply: 1 };
const attempt = { type: "attempt", ply: 1 };
const first = { type: "move", ply: 1 };
const review = { type: "review", ply: 1 };
const reply = { type: "move", ply: 2, data: { forced: true } };
const end = { type: "finished" };

test("a batch cannot leak a future score, forced reply or result before the animated move lands", () => {
  const batch = [turn, summary, attempt, first, review, reply, end];
  let game = receive(empty, batch, true);
  assert.deepEqual(game.events, [turn, summary, attempt]);
  assert.deepEqual(game.played, []);
  game = reveal(game, first);
  assert.deepEqual(game.played, [first]);
  assert.equal(reveal(game, reply), game);
  game = landed(game, first);
  assert.deepEqual(game.events, batch.slice(0, 5));
  game = reveal(game, reply);
  assert.equal(landed(game, first), game);
  assert.equal(reveal(game, end), game);
  game = reveal(landed(game, reply), end);
  assert.deepEqual(game.events, batch);
  assert.deepEqual(game.played, [first, reply]);
  assert.equal(game.motion, "finish");
});

test("SSE data arriving during playback and during the actual move keeps its original order", () => {
  const next = { type: "turn", ply: 2 };
  const answer = { type: "attempt", ply: 2, data: { resigned: true } };
  let game = receive(empty, [turn], true);
  game = receive(game, [summary, attempt, first], true);
  game = receive(game, [next], true);
  assert.equal(game.events.at(-1), attempt);
  game = receive(reveal(game, first), [answer, end], true);
  assert.equal(game.events.at(-1), first);
  game = landed(game, first);
  assert.equal(game.events.at(-1), answer);
  game = reveal(game, end);
  assert.deepEqual(game.events, [turn, summary, attempt, first, next, answer, end]);
  assert.deepEqual(game.played, [first]);
});

test("book moves land separately before the first turn and never count as model moves", () => {
  const e4 = { type: "opening_move", ply: 1 };
  const c5 = { type: "opening_move", ply: 2 };
  const queued = receive(empty, [e4, c5, turn, attempt, first], true);
  assert.deepEqual(queued.events, []);
  let game = landed(reveal(queued, e4), e4);
  assert.deepEqual(game.events, [e4]);
  game = reveal(game, c5);
  assert.deepEqual(game.events, [e4, c5]);
  assert.deepEqual(game.played, []);
  game = landed(game, c5);
  assert.deepEqual(game.events, [e4, c5, turn, attempt]);
  assert.deepEqual(reveal(game, first).played, [first]);
  assert.deepEqual(receive(queued, [], false).played, [first]);
});

test("leaving live or reducing motion catches up without replaying delayed callbacks", () => {
  const queued = receive(empty, [turn, attempt, first], true);
  for (const state of [queued, reveal(queued, first)]) {
    const resumed = receive(state, [reply, end], false);
    assert.deepEqual(resumed.events, [turn, attempt, first, reply, end]);
    assert.deepEqual(resumed.played, [first, reply]);
    assert.equal(resumed.motion, null);
    assert.equal(reveal(resumed, first), resumed);
    assert.equal(landed(resumed, first), resumed);
  }
});
