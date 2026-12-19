import test from "node:test";
import assert from "node:assert/strict";
import { Chess } from "chess.js";
import { MAX_PGN, TRAP, appendMainLine, exportPgn, follow, fromFen, fromPgn, pathToCursor, play, positionPgn, removeMove, threefold, updateNote } from "./game.ts";

test("nested sidelines retain their notes, selection and original main line", () => {
  const main = fromPgn('1.e4 e5 (1...c5 $1 {Sicilian} 2.Nf3 (2.Nc3 Nc6)) 2.Nf3 *');
  const sicilian = follow(main, 1, main.line[1].next[1]);
  const alternative = follow(sicilian, 2, sicilian.line[2].next[1]);
  const edited = updateNote(alternative, "Closed");
  const saved = exportPgn(edited);
  const restored = fromPgn(saved.pgn, edited.ply, pathToCursor(edited));
  assert.equal(saved.variations, 2);
  assert.equal(saved.annotations, 3);
  assert.equal(restored.line[restored.ply].move.san, "Nc3");
  assert.equal(restored.line[restored.ply].comment, "Closed");
  assert.equal(restored.line[2].comment, "Sicilian");
  assert.equal(restored.line.at(-1).move.san, "Nc6");
  assert.equal(fromPgn(saved.pgn).line.at(-1).fen, main.line.at(-1).fen);
});

test("extending a recorded line preserves annotations, variations and the correct result", () => {
  const pgn = '[Event "Practice"]\n[PlyCount "2"]\n\n1. f3 $2 {weak} e5 (1... d5 {also fine}) 1-0';
  const end = fromPgn(pgn).line.at(-1).fen;
  const result = appendMainLine(pgn, end, ["g4", "Qh4#"]);
  const game = fromPgn(result.pgn);
  assert.equal(game.headers.Event, "Practice");
  assert.equal(game.headers.Result, "0-1");
  assert.equal(game.headers.PlyCount, "4");
  assert.equal(game.line.at(-1).move.san, "Qh4#");
  assert.equal(game.line[1].comment, "weak");
  assert.deepEqual(game.line[1].nags, ["$2"]);
  assert.equal(game.line[1].next[1].comment, "also fine");
  assert.throws(() => appendMainLine(pgn, game.line[1].fen, ["g4"]));
});

test("an engine line can follow an existing fork, extend it, or fail without changing the source", () => {
  const game = fromPgn("1. e4 e5 (1... c5 {private} 2. Nf3) 2. Bc4 1-0", 1);
  const before = exportPgn(game).pgn;
  const extended = play(game, ["c5", "Nf3", "d6", "d4"]);
  assert.equal(extended.line[extended.ply].comment, "private");
  assert.equal(extended.line.at(-1).move.san, "d4");
  assert.equal(extended.headers.Result, "1-0");
  assert.equal(fromPgn(exportPgn(extended).pgn).line.at(-1).move.san, "Bc4");
  assert.throws(() => play(game, ["c5", "Nf3", "d6", "Qh8"]));
  assert.equal(exportPgn(game).pgn, before);
  assert.equal(play(game, []).ply, 1);
  assert.throws(() => play(game, Array(600).fill("Nf3")), /Too many moves/);
});

test("editing the main line updates an existing PlyCount and the result of a promoted variation", () => {
  const original = fromPgn('[PlyCount "5"]\n\n1. f3 e5 2. g4 d5 (2... Qh4# {mate}) 3. h3 *', 4);
  const promoted = removeMove(original);
  const reopened = fromPgn(exportPgn(promoted).pgn);
  assert.equal(reopened.headers.PlyCount, "4");
  assert.equal(reopened.headers.Result, "0-1");
  assert.equal(reopened.line[4].comment, "mate");
  assert.equal(original.headers.PlyCount, "5");
  const shortened = removeMove(reopened);
  assert.equal(shortened.headers.PlyCount, "3");
  assert.equal(shortened.headers.Result, "*");
  assert.equal(play(shortened, ["d5", "h3"]).headers.PlyCount, "5");
  assert.equal(play(fromFen(), ["e4"]).headers.PlyCount, undefined);
});

test("a repetition split across separate board edits agrees with the exported result", () => {
  const game = fromPgn("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 *");
  const repeated = play(game, ["Ng8"]);
  assert.equal(threefold(repeated), true);
  assert.equal(fromPgn(exportPgn(repeated).pgn).headers.Result, "1/2-1/2");
});

test("a continuation after a black underpromotion retains the custom position and sidelines", () => {
  const fen = "4k3/8/8/8/8/8/p7/4K3 b - - 0 34";
  const pgn = `[SetUp "1"]\n[FEN "${fen}"]\n\n34... a1=N (34... a1=Q+) *`;
  const updated = appendMainLine(pgn, fromPgn(pgn).line[1].fen, ["Kd2"]);
  const game = fromPgn(updated.pgn);
  assert.equal(game.line[0].fen, fen);
  assert.equal(game.line[0].next[1].move.san, "a1=Q+");
  assert.equal(game.line[2].move.number, 35);
  assert.equal(game.line[2].move.san, "Kd2");
});

test("a played side line can be removed without destroying the mate or disclosing private information", () => {
  const main = fromPgn(TRAP, 10);
  const played = play(main, ["Nxf7", "Qf6"]);
  assert.equal(played.line[played.ply].move.san, "Nxf7");
  assert.equal(played.line.at(-1).move.san, "Qf6");
  const shared = positionPgn(updateNote(played, "private"));
  assert.doesNotMatch(shared, /private|Qf6|Opening|Nd5|dxe5/);
  assert.equal(fromPgn(shared).line.at(-1).fen, played.line[played.ply].fen);
  assert.equal(exportPgn(removeMove(played)).pgn, exportPgn(main).pgn);
  assert.equal(new Chess(main.line.at(-1).fen).isCheckmate(), true);
});

test("FEN, black move numbers, underpromotion and a zero-ply cursor round trip", () => {
  const position = fromFen("4k3/8/8/8/8/8/p7/4K3 b - - 0 34");
  const edited = play(position, ["a1=N"]);
  const saved = exportPgn(edited);
  assert.match(saved.pgn, /34\.\.\. a1=N/);
  const imported = fromPgn(saved.pgn, 0);
  assert.equal(imported.line[imported.ply].fen, position.line[0].fen);
  assert.equal(imported.line[1].fen, edited.line[1].fen);
});

test("a line comment cannot conceal a game boundary in CR or mixed-line-ending files", () => {
  for (const end of ["\r", "\n", "\r\n"]) {
    const start = `[Event "Study"]${end}${end}1.e4 ; note${end}`;
    assert.equal(fromPgn(start + "1... c5 *").line.at(-1).move.san, "c5");
    for (const next of ["\r", "\n", "\r\n"]) {
      assert.throws(() => fromPgn(start + "\t" + next + "1... c5 *"), /game boundary/);
    }
  }
});

test("storage game boundaries cannot hide a move, while escape lines and multiline comments remain legal", () => {
  for (const text of [
    '[Event "A"] 1.e4 *', '[Event "A"] [Site "B"]\n\n1.d4 *', '1.e4 e5\n\n2.Nf3 *', '1.e4\r\n \r\n1...e5',
  ]) assert.throws(() => fromPgn(text), text);
  const source = '\uFEFF% export\r\n[Event "A"]\r\n% skip\r\n[Site "B"]\r\n\r\n1.e4 {one\n\ntwo}\r\n1...c5 *\n\n';
  const game = fromPgn(source);
  assert.equal(game.headers.Site, "B");
  assert.equal(game.line[1].comment, "one\n\ntwo");
  assert.deepEqual(game.line.slice(1).map(node => node.move.lan), ["e2e4", "c7c5"]);
});

test("a repeated position includes only moves on the chosen branch", () => {
  const main = fromPgn("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 ({not repeated} 4... e5)");
  assert.equal(threefold(main), true);
  assert.equal(main.line[7].comment, "");
  const alternative = follow(main, 7, main.line[7].next[1]);
  assert.equal(threefold(alternative), false);
  assert.equal(alternative.line[8].comment, "not repeated");
});

test("a shared link keeps the selected variation through the cursor but no answer or private metadata", () => {
  const root = fromPgn('[Event "Secret"]\n\n1. e4 e5 (1... c5 2. Nf3) 2. Bc4 *');
  const game = updateNote(follow(root, 1, root.line[1].next[1]), "secret note");
  const shared = positionPgn(game);
  assert.doesNotMatch(shared, /Secret|secret|e5|Bc4|Nf3/);
  const restored = fromPgn(shared, game.ply);
  assert.deepEqual(restored.line.slice(1).map(node => node.move.san), ["e4", "c5"]);
  assert.equal(restored.line[restored.ply].fen, game.line[game.ply].fen);
});

test("consecutive comments stay on their own line and variation when a study is reopened", () => {
  const pgn = "{root} { } {start} 1.e4 {main} ;second\n e5 ({before} {} ;alternative\n 1...c5 {after} {third}) *";
  const restored = fromPgn(exportPgn(fromPgn(pgn)).pgn, 2, [0, 1]);
  assert.deepEqual(restored.line.map(node => node.comment), [
    "root\nstart", "main\nsecond", "before\nalternative\nafter\nthird",
  ]);
  assert.equal(restored.line[1].next[0].comment, "");
});

test("notes containing closing braces, NUL and the encoding marker survive save and reopen", () => {
  for (const note of ["A } B \\ and { C", '%lab-note "literal"', "intro\0conclusion"]) {
    const game = updateNote(fromPgn("1. e4 e5 *", 1), note);
    const restored = fromPgn(exportPgn(game).pgn, game.ply, pathToCursor(game));
    assert.equal(restored.line[1].comment, note);
  }
});

test("the serialized study limit includes headers and escaped notes, without truncating downloads", () => {
  const game = fromPgn("1.e4 *");
  const overhead = exportPgn(updateNote(game, "a")).pgn.length - 1;
  const note = "a".repeat(MAX_PGN - overhead);
  const exact = exportPgn(updateNote(game, note));
  assert.equal(exact.tooLarge, false);
  assert.equal(fromPgn(exact.pgn).line[1].comment, note);
  const oversized = exportPgn(updateNote(game, note.slice(1) + "}"));
  assert.equal(oversized.tooLarge, true);
  assert.match(oversized.pgn, /\\u007d/);
  assert.throws(() => fromPgn(oversized.pgn));
});

test("a missing move cannot be silently removed by importing and exporting the legal prefix", () => {
  for (const pgn of ["1.e4 e5 2.", "1. e4 1... {missing} *", "1. e4 * 2.", "1. e4 e5 (1... c5 2.) *",
    "1. e4 e5 2. (1...c5) Nf3 *", "1. e4 e5 ($1 1...c5) *", "1. e4 % hidden moves\ne5 *"]) {
    assert.throws(() => fromPgn(pgn), pgn);
  }
});

test("compact results and comments between a number and its move preserve the whole line", () => {
  const game = fromPgn("1.e4\n% escaped line\n1... {plan} e5 (1... c5 2. Nf3) 2.Bc4*");
  assert.equal(game.line[1].comment, "plan");
  assert.equal(game.line[1].next[1].move.san, "c5");
  assert.equal(game.line[3].move.san, "Bc4");
  assert.equal(game.headers.Result, "*");
});

test("a saved variation path cannot extend past the end of the game", () => {
  assert.throws(() => fromPgn("1. e4 *", 1, [0, 0]));
});

test("reject invalid positions, illegal continuations and concatenated games", () => {
  assert.throws(() => fromFen("4k3/8/8/8/8/4R3/8/4K3 w - - 0 1"));
  assert.throws(() => fromFen("4k3/8/8/8/8/8/8/4K3 w KQ - 0 1"));
  assert.throws(() => fromFen("4k3/8/8/8/8/8/8/4K2R w KK - 0 1"));
  assert.throws(() => fromFen("4k3/8/8/4P3/8/8/8/4K3 w - d6 0 32"));
  const ep = fromFen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 32");
  assert.equal(play(ep, ["exd6"]).line[1].fen, "4k3/8/3P4/8/8/8/8/4K3 b - - 0 32");
  assert.throws(() => fromPgn("1. e4 e5 (1... d6 2. d5)"));
  assert.throws(() => fromPgn("1. d4 * 1. e4 *"));
  assert.throws(() => fromPgn("1. e4 e5 (1... c5"));
});
