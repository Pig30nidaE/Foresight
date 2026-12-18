import assert from "node:assert/strict";
import test from "node:test";
import { nextRecordCursor, recordBatch, recordPage } from "./records.ts";

function game(id, time) {
  return { game_id: `game-${id}`, played_at: new Date(time).toISOString() };
}

test("a tied end second can cross more than one page without dropping or repeating a game", () => {
  const games = Array.from({ length: recordBatch * 2 + 7 }, (_, index) =>
    game(index, index < recordBatch - 2 ? 3000 + (recordBatch - index) * 1000 : index < recordBatch * 2 + 2 ? 2000 : 1000));
  const loaded = [];
  let cursor;
  for (let page = 0; page < 3; page++) {
    const response = games.filter(item => !cursor || Date.parse(item.played_at) <= cursor.untilMs)
      .slice(0, recordBatch + (cursor?.seen.length ?? 0));
    const data = recordPage(response, cursor);
    loaded.push(...data);
    cursor = nextRecordCursor(data, cursor);
  }
  assert.deepEqual(loaded, games);
  assert.equal(cursor, undefined);
});

test("a provider may reorder games within a timestamp or remove the last game", () => {
  const first = Array.from({ length: recordBatch }, (_, i) => game(i, i < recordBatch - 1 ? 3000 : 2000));
  const cursor = nextRecordCursor(first);
  const sameTime = game(100, 2000), older = game(101, 1000);
  assert.deepEqual(recordPage([sameTime, first.at(-1), older], cursor), [sameTime, older]);
  assert.deepEqual(recordPage([first.at(-1)], cursor), []);
  const removed = Array.from({ length: recordBatch + 1 }, (_, i) => game(i + 100, 1000 - i));
  assert.deepEqual(recordPage(removed, cursor), removed.slice(0, -1));
});
