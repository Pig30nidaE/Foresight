"use client";

import { useMemo } from "react";
import { positionLine } from "../lib/manuscript";
import type { Paper, PaperSummary } from "../api";
import ForumPgnReplay, { type ReplayControl } from "./ForumPgnReplay";
import styles from "./forum-paper.module.css";

type Props = {
  fen?: string | null;
  pgn?: string | null;
  annotations?: unknown;
  paper?: PaperSummary | Paper | null;
  board?: boolean;
  published?: boolean;
  control?: ReplayControl;
};

export default function ForumPositionFigure({ fen, pgn, board, ...props }: Props) {
  const positions = useMemo(() => positionLine(fen, pgn), [fen, pgn]);
  if (!pgn?.trim() && !fen) return null;
  return (
    <figure className={board ? "min-w-0" : styles.figure}>
      <ForumPgnReplay key={pgn || fen} positions={positions} pgn={pgn} board={board} {...props} />
    </figure>
  );
}
