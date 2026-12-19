import assert from "node:assert/strict";
import test from "node:test";
import { gameRows, nextRecordCursor, ratingHistory, recordBatch, recordPage } from "./records.ts";

function game(id, time) {
  return { game_id: `game-${id}`, played_at: new Date(time).toISOString() };
}

test("Chess.com never attributes a missing rated result to the next game", () => {
  const base = { platform: "chess.com", white: "Alpha", black: "Beta", time_class: "blitz", rated: true };
  const raw = [1573, 1567, null, 1486, 1906, 1470].map((score, i) => ({
    ...base, ...game(i, 999 - i), rated: i !== 4, rating_white: score,
  }));
  raw.splice(1, 0, { ...raw[0], game_id: "other-pool", time_class: "rapid", rating_white: 2130 });
  const rows = gameRows(raw, "ALPHA");
  assert.deepEqual(rows.map(row => row.change), [6, null, null, null, 16, null, null]);
  const history = ratingHistory(rows, 1000);
  assert.deepEqual(history.blitz.map(p => p.rating), [1470, 1486, 1567, 1573]);
  assert.deepEqual(history.rapid.map(p => p.rating), [2130]);
});

test("the 30-day chart includes the starting point, not invalid dates or future games", () => {
  const end = Date.UTC(2028, 2, 1);
  const start = end - 30 * 86400000;
  const base = { platform: "lichess", black: "Beta", white: "Alpha", time_class: "rapid",
    rated: true, rating_black: 1510, rating_change: 7 };
  const games = [end + 1, end, start, start - 1].map((t, i) => ({ ...base, ...game(i, t), rating_black: 1510 - i }));
  games.push({ ...base, game_id: "broken", played_at: "not-a-date" });
  const rows = gameRows(games, "beta");
  const points = ratingHistory(rows, end).rapid;
  assert.deepEqual(points.map(p => [p.date.getTime(), p.rating]), [[start, 1508], [start, 1515], [end, 1516]]);
  assert.equal(rows.at(-1).date, null);
});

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
