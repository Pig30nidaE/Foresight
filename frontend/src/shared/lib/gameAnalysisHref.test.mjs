import assert from "node:assert/strict";
import test from "node:test";
import { buildGameAnalysisHrefFromDashboard, parseReviewDepth } from "./gameAnalysisHref.ts";

test("analysis links keep an explicit supported depth without converting other settings to a deeper review", () => {
  for (const value of [12, 18, 24, 17.9, 24.2, 25, -18, NaN, Infinity]) {
    const href = buildGameAnalysisHrefFromDashboard("/dashboard?platform=lichess&username=Alice", "sample", value);
    const query = new URL(href, "https://example.org").searchParams;
    const expected = [12, 18, 24].includes(value) ? value : undefined;
    assert.equal(parseReviewDepth(query.get("depth")), expected);
    assert.equal(parseReviewDepth(value), expected);
  }
  for (const value of ["018", "0x18", "2.4e1", "24.0", " 24", [24], null]) {
    assert.equal(parseReviewDepth(value), undefined);
  }
});
