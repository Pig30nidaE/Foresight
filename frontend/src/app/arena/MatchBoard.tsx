"use client";

import { memo, useMemo } from "react";
import { Chess } from "chess.js";
import { Chessboard } from "react-chessboard";
import { checkedKing } from "./board-lens.mjs";
import KingMark from "./KingMark";
import styles from "./arena.module.css";

export const BOARD_MOVE_MS = 310;

export default memo(function MatchBoard({ id = "arena-match", fen, lastMove, live, reducedMotion }: {
  id?: string;
  fen: string; lastMove?: string; live: boolean; reducedMotion: boolean;
}) {
  const origin = lastMove?.slice(0, 2);
  const destination = lastMove?.slice(2, 4);
  const king = useMemo(() => checkedKing(new Chess(fen)), [fen]);
  return <Chessboard options={{
      id,
      position: fen,
      allowDragging: false,
      allowDrawingArrows: false,
      showAnimations: !reducedMotion,
      animationDurationInMs: BOARD_MOVE_MS,
      boardStyle: { width: "100%", aspectRatio: "1" },
      lightSquareStyle: { backgroundColor: "#e7dfcf" },
      darkSquareStyle: { backgroundColor: "#859786" },
      lightSquareNotationStyle: { color: "#334b65" },
      darkSquareNotationStyle: { color: "#f0f5fc" },
      squareRenderer: ({ square, children }) => <div className={styles.matchSquare}
        style={{ backgroundColor: king?.mate && square === king.square ? "var(--mate-square)" :
          square === origin ? "#466784" : square === destination ? "#557d9a" : undefined }}>
        {children}
        {king?.square === square ? <KingMark mate={king.mate} square={square} /> :
          square === destination && <span key={lastMove} className={styles.moveHighlight} data-live={live} aria-hidden="true" />}
      </div>,
    }} />;
});
