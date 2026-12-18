import assert from "node:assert/strict";
import test from "node:test";
import { providerGameHref } from "./providerGame.ts";

test("analysis links keep the Chess.com time mode and Lichess perspective", () => {
  assert.equal(providerGameHref("https://chess.com/game/daily/123?ref=foo", true),
    "https://www.chess.com/analysis/game/daily/123/analysis");
  assert.equal(providerGameHref("http://www.chess.com/game/live/0123"),
    "https://www.chess.com/analysis/game/live/0123/analysis");
  const game = "https://lichess.org/AbCd12Fh/black";
  assert.equal(providerGameHref(game), game);
  assert.equal(providerGameHref(`${game}?ref=foo#32`, true), `${game}#analysis`);
  assert.equal(providerGameHref(`${game}#analysis`, true), `${game}#analysis`);
});

test("unrelated export links are not offered as games", () => {
  for (const url of [null, "", "https://example.org/game/live/123", "https://notlichess.org/AbCd12Fh",
    "https://lichess.org/study/abc", "https://www.chess.com/game/live/123abc"]) {
    assert.equal(providerGameHref(url, true), null);
  }
});
