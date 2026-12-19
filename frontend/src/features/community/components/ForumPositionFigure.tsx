"use client";

import { memo, useMemo } from "react";
import { positionLine } from "../lib/manuscript";
import type { PgnReplayPosition } from "../lib/forumChess";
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
  positions?: PgnReplayPosition[];
};

export default memo(function ForumPositionFigure({ fen, pgn, board, positions: prepared, ...props }: Props) {
  const positions = useMemo(() => prepared ?? positionLine(fen, pgn), [prepared, fen, pgn]);
  if (!pgn?.trim() && !fen) return null;
  return (
    <figure className={board ? "min-w-0" : styles.figure}>
      <ForumPgnReplay key={pgn || fen} positions={positions} pgn={pgn} board={board} {...props} />
    </figure>
  );
});
