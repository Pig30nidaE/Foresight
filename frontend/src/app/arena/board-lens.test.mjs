import test from "node:test";
import assert from "node:assert/strict";
import { Chess } from "chess.js";
import { checkedKing, inspectSquare } from "./board-lens.mjs";

const inspect = (fen, square) => inspectSquare(new Chess(fen), square);

test("only the checked king is marked; stalemate is not mate", () => {
  assert.equal(checkedKing(new Chess()), null);
  assert.deepEqual(checkedKing(new Chess("k3r3/8/8/8/8/8/8/4K3 w - - 0 1")), { square: "e1", mate: false });
  assert.deepEqual(checkedKing(new Chess("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")), { square: "h8", mate: true });
  assert.equal(checkedKing(new Chess("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")), null);
  const board = new Chess();
  for (const move of ["f3", "e5", "g4", "Qh4#"]) board.move(move);
  assert.deepEqual(checkedKing(board), { square: "e1", mate: true });
  board.undo();
  assert.equal(checkedKing(board), null);
});

test("pinned pieces retain attack geometry but cannot move off the pin", () => {
  const lens = inspect("k3r3/8/8/8/8/8/4R3/4K3 w - - 0 1", "e2");
  assert.ok(lens.attacks.includes("d2"));
  assert.ok(!lens.legal.includes("d2"));
  assert.ok(lens.captures.includes("e8"));
});

test("pawn attacks distinguish defended pieces from forward moves", () => {
  const lens = inspect("4k3/8/8/8/3P4/2N1p3/8/4K3 w - - 0 1", "d4");
  assert.deepEqual(lens.attacks, ["c5", "e5"]);
  assert.ok(lens.legal.includes("d5"));
  const black = inspect("4k3/8/8/8/3P4/2N1p3/8/4K3 w - - 0 1", "e3");
  assert.deepEqual(black.attacks, ["d2", "f2"]);
  assert.deepEqual(black.legal, []);
  const defended = inspect("4k3/8/8/2N5/3P4/8/8/4K3 w - - 0 1", "d4");
  assert.deepEqual(defended.defended, ["c5"]);
});

test("en passant is a capture; castling is legal only when permitted", () => {
  const pawn = inspect("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5");
  assert.ok(pawn.captures.includes("d6"));
  const king = inspect("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1");
  assert.ok(king.legal.includes("g1") && king.legal.includes("c1"));
  const checked = inspect("k3r3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1");
  assert.ok(!checked.legal.includes("g1") && !checked.legal.includes("c1"));
});

test("legal moves answer check and knight attacks jump over pieces", () => {
  const rook = inspect("k3r3/8/8/8/8/8/8/R3K3 w Q - 0 1", "a1");
  assert.deepEqual(rook.legal, []);
  const knight = inspect(new Chess().fen(), "b1");
  assert.deepEqual(knight.legal.sort(), ["a3", "c3"]);
  assert.ok(knight.defended.includes("d2"));
  assert.ok(knight.attacks.includes("c3"));
});
