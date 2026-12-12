import { test } from "node:test";
import assert from "node:assert/strict";
import { Chess } from "chess.js";
import { advance, analysisAt, atReceipt, choiceFrame, frameFor, initialCursor, mentionsOf } from "./analysis-replay.mjs";

const root = new Chess().fen();
const record = { attempt: 2, text: "1. e4 e5 or 1. d4", chunks: [{ end: 5, ms: 700 }, { end: 17, ms: 1700 }],
  analysis: { lines: [["e2e4", "e7e5"], ["d2d4"], ["g1f3", "g1h3"]], comment: "Center" } };
const current = analysisAt(root, record, "d2d4", { best_uci: "e2e4", pv: ["d2d4", "g8f6"] });

test("a JSON line must be legal in full; identical summary and JSON evidence share one replay", () => {
  assert.deepEqual(current.candidates.map(c => c.moves.map(m => m.san)), [["e4", "e5"], ["d4"]]);
  assert.equal(current.rejected, 1);
  assert.equal(current.candidates[0].evidence.excerpt, "1. e4 e5");
  assert.deepEqual(current.candidates[0].json, ["e2e4", "e7e5"]);
  assert.deepEqual(current.references.map(c => c.moves.map(m => m.san)), [["d4"], ["e4"], ["d4", "Nf6"]]);
});

test("each branch starts at the root, returns there, stops, and new stream evidence plays only once", () => {
  let cursor = initialCursor;
  const frames = [];
  for (let tick = 0; tick < 15; tick++) {
    const { line, step, running } = frameFor(cursor, current, true);
    frames.push(step ? line.moves[step - 1].san : "root");
    if (!running) break;
    cursor = advance(cursor, line.id, step, line.moves.length);
  }
  assert.deepEqual(frames, ["root", "e4", "e5", "root", "d4", "root"]);
  assert.equal(frameFor(cursor, current, true).running, false);
  const appended = analysisAt(root, { ...record, text: record.text + "; 1. Nf3" });
  const next = frameFor(cursor, appended, true);
  assert.equal(next.line.moves[0].san, "Nf3");
  assert.equal(next.step, 0);
  assert.equal(next.running, true);
});

test("receipt of an answer cannot light its chip until every line has played and alternatives have settled", () => {
  const analysis = analysisAt(root, record);
  const winner = { uci: "g1f3", san: "Nf3" };
  let cursor = initialCursor;
  const lights = (active, lit) => choiceFrame(analysis, cursor, active, winner, lit).choices.map(c => [c.move.san, c.status]);
  assert.deepEqual(lights("e2e4", 0), [["e4", "reviewing"], ["d4", "considering"]]);
  cursor = advance(cursor, analysis.sequence[0].id, 2, 2);
  assert.deepEqual(lights("d2d4", 0), [["e4", "reviewed"], ["d4", "reviewing"]]);
  cursor = advance(cursor, analysis.sequence[1].id, 1, 1);
  assert.deepEqual(lights(undefined, 1), [["e4", "alternative"], ["d4", "reviewed"]]);
  assert.deepEqual(lights(undefined, 2), [["e4", "alternative"], ["d4", "alternative"]]);
  assert.deepEqual(lights(undefined, 3).at(-1), ["Nf3", "played"]);
  assert.equal(choiceFrame(analysis, cursor, undefined, winner, 3).remaining, 0);
});

test("an explicit preference may be overturned and a resignation never invents a choice", () => {
  const analysis = analysisAt(root, { text: "I choose d4. Consider e4.", attempt: 1 });
  const done = { ...initialCursor, done: Object.fromEntries(analysis.sequence.map(c => [c.id, c.moves.length])) };
  const winner = { uci: "e2e4", san: "e4" };
  const statuses = (answer, tick) => choiceFrame(analysis, done, undefined, answer, tick).choices.map(c => c.status);
  assert.deepEqual(statuses(undefined, 0), ["preferred", "reviewed"]);
  assert.deepEqual(statuses(winner, 1), ["alternative", "reviewed"]);
  assert.deepEqual(statuses(winner, 2), ["alternative", "played"]);
});

test("a late continuation at the same source offset is shown once before settling a decision", () => {
  const first = analysisAt(root, { text: "1. e4", attempt: 1 });
  const extended = analysisAt(root, { text: "1. e4 e5", attempt: 1 });
  const returned = advance(initialCursor, first.sequence[0].id, 1, 1);
  const next = frameFor(returned, extended, true);
  assert.equal(next.running, true);
  assert.equal(next.line.moves.at(-1).san, "e5");
  assert.equal(frameFor(advance(returned, next.line.id, 2, 2), extended, true).running, false);
});

test("a rejected playable variation is not marked red before its own review", () => {
  const analysis = analysisAt(root, { text: "Consider e4 or d4. Avoid d4.", attempt: 1 });
  const before = choiceFrame(analysis, initialCursor, "e2e4", undefined, 0);
  assert.deepEqual(before.choices.map(c => c.status), ["reviewing", "considering"]);
  const done = advance(initialCursor, analysis.sequence[1].id, 1, 1);
  assert.equal(choiceFrame(analysis, done, undefined, undefined, 0).choices[1].status, "rejected");
});

test("a shorter repeated mention remains selectable but is not automatically replayed", () => {
  const repeated = analysisAt(root, { attempt: 1, text: "1. e4 e5. I choose 1. e4." });
  assert.deepEqual(repeated.candidates.map(c => c.evidence.excerpt), ["1. e4 e5", "1. e4"]);
  const done = advance(initialCursor, repeated.candidates[0].id, 2, 2);
  assert.equal(frameFor(done, repeated, true).running, false);
});

test("paused, reduced-motion and reference-only views never start the queue; single run returns and stops", () => {
  assert.equal(frameFor(initialCursor, current, false).running, false);
  assert.equal(frameFor(initialCursor, analysisAt(root, undefined, "e2e4"), true).running, false);
  const once = { ...initialCursor, id: "reply", mode: "once", step: 2 };
  const end = frameFor(advance(once, "reply", 2, 2), current, true);
  assert.equal(end.step, 0);
  assert.equal(end.line.id, "reply");
  assert.equal(end.running, false);
});

test("scrub uses actual chunk boundaries and excludes the later answer", () => {
  const partial = atReceipt(record, 1);
  assert.equal(atReceipt(record, 0).text, "");
  assert.equal(partial.text, "1. e4");
  assert.equal(partial.analysis, undefined);
  assert.deepEqual(analysisAt(root, partial).candidates.map(c => c.moves.map(m => m.san)), [["e4"]]);
  assert.equal(atReceipt(record, null).analysis.comment, "Center");
});

test("preferences evolve with the visible text; only the final move settles unchosen alternatives", () => {
  const pieces = ["Consider e4 or d4. If Nf3, then d5. ", "I choose d4. ", "Avoid d4; I choose e4."];
  const turn = { attempt: 1, text: pieces.join(""), chunks: pieces.map((_, i) => ({ end: pieces.slice(0, i + 1).join("").length })) };
  const statuses = (index, move) => Object.fromEntries(analysisAt(root, atReceipt(turn, index), move).choices.map(c => [c.move.san, c.status]));
  assert.deepEqual(statuses(1), { e4: "considering", d4: "considering", Nf3: "considering" });
  assert.deepEqual(statuses(2), { e4: "considering", d4: "preferred", Nf3: "considering" });
  assert.deepEqual(statuses(3), { e4: "preferred", d4: "rejected", Nf3: "considering" });
  assert.deepEqual(statuses(null, "g1f3"), { e4: "alternative", d4: "rejected", Nf3: "played" });
});

test("root choices merge branches and never list threats, unverified claims or engine-only moves", () => {
  const report = analysisAt(root, { attempt: 1, text: "1. e4 e5. Avoid 1. d4. The opponent threatens e5. Avoid 2. c4.",
    analysis: { lines: [["e2e4", "c7c5"], ["d2d4", "d7d5"]] } }, "g1f3", { best_uci: "b1c3" });
  assert.deepEqual(report.choices.map(c => [c.move.san, c.status]), [["e4", "alternative"], ["d4", "rejected"], ["Nf3", "played"]]);
  assert.equal(analysisAt(root, { attempt: 1, text: "Avoid e5." }).choices.length, 0);
  assert.equal(analysisAt(root, { attempt: 1, text: "I could play Nf3." }).choices[0].status, "considering");
  assert.equal(analysisAt(root, { attempt: 1, text: "I would not choose d4." }).choices[0].status, "rejected");
  assert.equal(analysisAt(root, { attempt: 1, text: "I might choose Nf3." }).choices[0].status, "considering");
  assert.equal(analysisAt(root, { attempt: 1, text: "Avoid e4." }, "e2e4").choices[0].status, "played");
});

test("prior mentions require a whole move token, not a capture suffix or a different castling side", () => {
  const earlier = ["Nxe5+", "Nxe5ish", "e5", "O-O-O", "O-O"].map(text => ({ attempts: [{ text }] }));
  for (const [san, index] of [["Nxe5", 0], ["e5", 2], ["O-O", 4]]) {
    assert.deepEqual(mentionsOf(earlier, { san, uci: "b1a3" }), [earlier[index]]);
  }
});
