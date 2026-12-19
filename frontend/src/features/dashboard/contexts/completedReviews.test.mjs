import assert from "node:assert/strict";
import { test } from "node:test";
import { REVIEW_DEPTHS } from "../../../shared/lib/gameAnalysisHref.ts";
import { readCompletedReviews, reviewId, writeCompletedReviews } from "./completedReviews.ts";

function game(gameId) {
  const move = {
    halfmove: 0, move_number: 1, color: "white", san: "e4", uci: "e2e4", annotation: null,
    fen_before: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    fen_after: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    tier: null, played: null, top_moves: [],
  };
  const player = (color, analyzed_moves) => ({
    color, username: color, total_moves: analyzed_moves.length, analyzed_moves, tier_counts: { book: 0 },
    accuracy: null, unclassified_moves: analyzed_moves.length,
  });
  return {
    id: reviewId("lichess", gameId, 12), platform: "lichess", gameId, pgn: "1. e4 *", depth: 12,
    label: gameId, reviewProof: "transient-proof",
    result: {
      game_id: gameId, depth: 12, phase: "refining", nodes_budget: 1000, engine: "Stockfish",
      white_player: "white", black_player: "black",
      white_analysis: player("white", [move]), black_analysis: player("black", []),
    },
  };
}

function browser(t, capacity) {
  const data = new Map();
  globalThis.window = { localStorage: {
    getItem: key => data.get(key) ?? null,
    setItem(key, value) {
      if (value.length > capacity) throw new DOMException("full", "QuotaExceededError");
      data.set(key, value);
    },
    removeItem: key => data.delete(key),
  } };
  t.after(() => { delete globalThis.window; });
  return data;
}

test("a full cache restores the newest complete game without storing its proof or evicting the live queue", t => {
  const newest = game("new");
  const data = browser(t, JSON.stringify([newest]).length);
  const live = [game("old"), newest];
  writeCompletedReviews("owner", live.values());
  assert.doesNotMatch(data.get("owner"), /transient-proof/);
  const saved = readCompletedReviews("owner", REVIEW_DEPTHS);
  assert.deepEqual([...saved.keys()], [newest.id]);
  assert.equal(saved.get(newest.id).progress, 1);
  assert.equal(live[0].gameId, "old");
});

test("an oversized replacement cannot resurrect a deleted game or clear another account", t => {
  const data = browser(t, 20);
  data.set("owner", JSON.stringify([game("deleted")]));
  data.set("other", JSON.stringify([game("other")]));
  writeCompletedReviews("owner", [game("long")]);
  assert.equal(readCompletedReviews("owner", REVIEW_DEPTHS).size, 0);
  assert.ok(readCompletedReviews("other", REVIEW_DEPTHS).has(game("other").id));
});

test("a malformed, incomplete or mismatched review does not block a later intact one", t => {
  const data = browser(t, 10000);
  const incomplete = game("incomplete");
  incomplete.result.white_analysis.analyzed_moves = [];
  const mismatched = game("mismatch");
  mismatched.result.game_id = "other";
  const wrongPlayer = game("unknown-player");
  wrongPlayer.result.white_player = {};
  const intact = game("intact");
  data.set("owner", JSON.stringify([null, { ...game("missing"), result: { phase: "refining", depth: 12, game_id: "missing" } }, incomplete, mismatched, wrongPlayer, intact]));
  const saved = readCompletedReviews("owner", REVIEW_DEPTHS);
  assert.deepEqual([...saved.keys()], [intact.id]);
  assert.equal(saved.get(intact.id).reviewProof, undefined);
});

test("invalid positions, opening labels, accuracy and mismatched grade counts cannot reach a restored review", t => {
  const data = browser(t, 50000);
  const damaged = [
    (p, m) => { m.fen_before = "not a position"; },
    (p, m) => { m.fen_after = m.fen_before; },
    (p, m, r) => { r.opening = { name: {} }; },
    p => { p.accuracy = 101; },
    p => { p.tier_counts.book = 1; p.unclassified_moves = 0; },
    p => { p.unclassified_moves = -1; },
  ].map((change, i) => {
    const entry = game(`damaged-${i}`);
    const player = entry.result.white_analysis;
    change(player, player.analyzed_moves[0], entry.result);
    return entry;
  });
  const intact = game("book");
  intact.result.white_analysis.analyzed_moves[0].tier = "book";
  intact.result.white_analysis.tier_counts.book = 1;
  intact.result.white_analysis.unclassified_moves = 0;
  data.set("owner", JSON.stringify([intact, ...damaged]));
  assert.deepEqual([...readCompletedReviews("owner", REVIEW_DEPTHS).keys()], [intact.id]);
});

test("broken plies, obsolete depth and malformed engine lines cannot displace a valid Black start", t => {
  const data = browser(t, 50000);
  const black = game("black");
  const { white_analysis: w, black_analysis: b } = black.result;
  const before = w.analyzed_moves[0].fen_after;
  black.pgn = `[SetUp "1"]\n[FEN "${before}"]\n\n1... e5 *`;
  const line = {
    uci: "e7e5", san: "e5", cp: 0, mate: null, rank: 1, depth: 8, expected_score: 0.5,
    pv: ["e7e5"], pv_san: "1... e5", wdl: { wins: 0, draws: 1000, losses: 0 },
  };
  b.analyzed_moves.push({
    ...w.analyzed_moves.pop(), color: "black", uci: "e7e5", san: "e5", played: line,
    fen_before: before, fen_after: "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    top_moves: [line],
  });
  w.unclassified_moves = w.total_moves = 0;
  b.unclassified_moves = b.total_moves = 1;
  const old = game("old");
  old.depth = old.result.depth = 14;
  old.id = reviewId(old.platform, old.gameId, old.depth);
  const damaged = [null, { halfmove: 2 }, { san: {} }, { top_moves: [null] },
    { top_moves: [{ ...line, pv: [42] }] }, { played: { ...line, wdl: null } }].map((change, index) => {
    const entry = game(String(index));
    const moves = entry.result.white_analysis.analyzed_moves;
    moves[0] = change && { ...moves[0], ...change };
    return entry;
  });
  data.set("owner", JSON.stringify([black, old, ...damaged]));
  const restored = readCompletedReviews("owner", REVIEW_DEPTHS);
  assert.deepEqual([...restored.keys()], [black.id]);
  assert.equal(restored.get(black.id).result.black_analysis.analyzed_moves[0].played.cp, 0);
});
