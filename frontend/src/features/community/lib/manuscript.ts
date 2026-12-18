import { Chess } from "chess.js";
import { exportPgn, fromPgn, type Position } from "@/features/lab/analysis/game";
import type { ArticleDraft, ForumPostDetail, Paper } from "../api";
import { DEFAULT_START_FEN, positionsFromPgnText, type PgnReplayPosition } from "./forumChess";

export const emptyPaper: Paper = {
  kind: "research", topic: "tactics", abstract: "", opening: "", discussion: "",
  notes: {}, variation: "", variation_ply: 0, ply: null,
};

export type Attachment = Pick<ArticleDraft, "fen_initial" | "pgn_text" | "board_annotations">;
export type Manuscript = ArticleDraft | ForumPostDetail;
export const noPosition: Attachment = { fen_initial: null, pgn_text: null, board_annotations: null };

type Seed = { title?: string; fen?: string; pgn?: string; ply?: number; path?: number[]; opening?: string | null };

export function startArticle(seed: Seed = {}): ArticleDraft {
  const fen = seed.fen ? new Chess(seed.fen).fen() : null;
  const paper: Paper = { ...emptyPaper, notes: {}, opening: seed.opening ?? "", ply: 0 };
  const draft: ArticleDraft = {
    title: seed.title ?? "", body: "", thumbnail_image_url: null, board_annotations: null,
    fen_initial: fen, pgn_text: seed.pgn?.trim() || null, paper,
  };
  if (!draft.pgn_text) return draft;
  if (seed.path) {
    // Lab may be focused inside a variation. Promote that route in the manuscript
    // copy, retaining the original game and all other branches in the PGN.
    const game = fromPgn(draft.pgn_text, seed.ply, seed.path);
    const { line } = game;
    draft.fen_initial = line[0].fen;
    paper.ply = game.ply;
    paper.opening ||= game.headers.Opening || "";
    for (let i = 0; i < line.length; i++) {
      const node = line[i];
      const choice = node.next.indexOf(line[i + 1]);
      if (choice > 0) node.next.unshift(...node.next.splice(choice, 1));
      if (node.comment) paper.notes[i] = node.comment;
      if (!paper.variation && node.next.length > 1) {
        const moves = [];
        for (let next: Position | undefined = node.next[1]; next?.move; next = next.next[0]) moves.push(next.move.san);
        paper.variation = moves.join(" ");
        paper.variation_ply = i;
      }
    }
    if (seed.path.some(Boolean)) draft.pgn_text = exportPgn(game).pgn;
    return draft;
  }
  const positions = positionsFromPgnText(draft.pgn_text);
  if (!positions) throw new Error("Invalid PGN");
  const selected = fen && seed.ply == null ? positions.findIndex(entry => entry.fen === fen) : -1;
  paper.ply = selected >= 0 ? selected : Math.min(Math.max(0, seed.ply ?? positions.length - 1), positions.length - 1);
  draft.fen_initial = positions[0].fen;
  return draft;
}

export function positionLine(fen?: string | null, pgn?: string | null): PgnReplayPosition[] {
  return (pgn && positionsFromPgnText(pgn)) || [{ fen: fen || DEFAULT_START_FEN, san: "" }];
}

export function moveLabel(positions: PgnReplayPosition[], index: number, full = false) {
  if (!index) return "";
  const [, side, , , , num] = positions[index - 1].fen.split(" ");
  const prefix = side === "w" ? `${num}.` : (full || index === 1 ? `${num}...` : "");
  return prefix + positions[index].san;
}

/** A variation is a short, legal SAN continuation from a specific main-line position. */
export function variationLine(fen: string | undefined, text?: string) {
  if (!text?.trim()) return [];
  if (!fen) return null;
  try {
    const board = new Chess(fen);
    const line: PgnReplayPosition[] = [{ fen, san: "" }];
    const tokens = text.replace(/\d+\.{1,3}/g, " ").trim().split(/\s+/);
    for (const token of tokens) {
      const { san, from, to } = board.move(token);
      line.push({ fen: board.fen(), san, from, to });
    }
    return line;
  } catch {
    return null;
  }
}
