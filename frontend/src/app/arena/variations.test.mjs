import test from "node:test";
import assert from "node:assert/strict";
import { Chess } from "chess.js";
import { extractSummaryLines, validateVariation } from "./variations.mjs";

const start = new Chess().fen();
const parse = (text, fen = start) => extractSummaryLines(fen, [{ attempt: 1, text }]).map((line) => line.moves.map((move) => move.san));

test("keeps numbered alternatives and prose boundaries separate", () => {
  assert.deepEqual(parse("1. e4 e5 2. Nf3; 또는 1. d4 d5\n1. c4 e5"), [
    ["e4", "e5", "Nf3"], ["d4", "d5"], ["c4", "e5"],
  ]);
  assert.deepEqual(parse("e4 or d4"), [["e4"], ["d4"]]);
});

test("never bridges illegal moves, gaps, or mismatched move numbers", () => {
  assert.deepEqual(parse("1. e4 e6 2. e4 Nf6"), [["e4", "e6"]]);
  assert.deepEqual(parse("e4 ??? e5"), [["e4"]]);
  assert.deepEqual(parse("1. e4 3. Nf3"), [["e4"]]);
  assert.deepEqual(parse("1.e4 e5 2.Nf3"), [["e4", "e5", "Nf3"]]);
  assert.deepEqual(parse("9.e4"), []);
});

test("does not find moves inside prose words or accept ambiguous SAN", () => {
  assert.deepEqual(parse("the e4square and Nf3ish plans are interesting"), []);
  const ambiguous = "4k3/8/8/8/8/8/3N3N/4K3 w - - 0 1";
  assert.deepEqual(parse("Nf3", ambiguous), []);
  assert.deepEqual(parse("Ndf3", ambiguous), [["Ndf3"]]);
});

test("accepts castling, promotions and coordinate notation", () => {
  assert.deepEqual(parse("1. O-O", "4k3/8/8/8/8/8/8/4K2R w K - 0 1"), [["O-O"]]);
  assert.deepEqual(parse("1. a8=Q+", "4k3/P7/8/8/8/8/8/4K3 w - - 0 1"), [["a8=Q+"]]);
  assert.deepEqual(parse("e2e4 e7e5 g1f3"), [["e4", "e5", "Nf3"]]);
});

test("validates engine PV independently from each public summary", () => {
  const summaries = extractSummaryLines(start, [{ attempt: 1, text: "e4 e5" }, { attempt: 2, text: "d4 d5" }]);
  assert.deepEqual(summaries.map((line) => [line.attempt, line.moves.map((move) => move.san)]), [[1, ["e4", "e5"]], [2, ["d4", "d5"]]]);
  assert.deepEqual(validateVariation(start, ["c2c4", "e7e5", "g1f3"]).map((move) => move.san), ["c4", "e5", "Nf3"]);
  assert.deepEqual(validateVariation(start, ["e2e4", "g1f3", "e7e5"]).map((move) => move.san), ["e4"]);
});

test("literal coordinate pairs and named pieces are not pawn moves to the same square", () => {
  assert.deepEqual(parse("I think picking b8 to c6 is good", "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"), [["Nc6"]]);
  const chess = new Chess();
  for (const move of ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]) chess.move(move);
  assert.deepEqual(parse("the bishop move to a4 after b5", chess.fen()), [["Ba4"]]);
  assert.deepEqual(parse("The bishop on a4 needs to move to b3.", chess.fen()), []);
  assert.deepEqual(parse("castle kingside (e1 → g1)", "4k3/8/8/8/8/8/8/4K2R w K - 0 1"), [["O-O"]]);
});

test("records the verbatim passage for each explicit continuation and alternative", () => {
  const text = "If 1. e4, Black replies e5, then 2. Nf3; or 1. d4 d5.";
  const lines = extractSummaryLines(start, [{ attempt: 7, text }]);
  assert.deepEqual(lines.map(({ attempt, excerpt, moves }) => ({
    attempt, excerpt, moves: moves.map(({ san }) => san),
  })), [
    { attempt: 7, excerpt: "If 1. e4, Black replies e5, then 2. Nf3", moves: ["e4", "e5", "Nf3"] },
    { attempt: 7, excerpt: "1. d4 d5", moves: ["d4", "d5"] },
  ]);
  assert.deepEqual(parse("If Nf3, then ... d5, followed by g3"), [["Nf3", "d5", "g3"]]);
});

test("does not turn negative, quoted, disconnected or alternative prose into continuations", () => {
  assert.deepEqual(parse("Do not play 1. e4; instead play 1. d4 d5"), [["d4", "d5"]]);
  assert.deepEqual(parse("1. e4, then not e5"), [["e4"]]);
  assert.deepEqual(parse("1. e4. Black considers e5. 1. d4 d5"), [["e4"], ["d4", "d5"]]);
  assert.deepEqual(parse("1. e4 or 1. d4 d5"), [["e4"], ["d4", "d5"]]);
  assert.deepEqual(parse("The square 'e4' is important."), []);
  assert.deepEqual(parse("1. e4, White replies e5"), [["e4"]]);
});
