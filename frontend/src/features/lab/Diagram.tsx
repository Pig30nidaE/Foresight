import { memo } from "react";
import type { Move } from "chess.js";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import styles from "./diagram.module.css";

type Props = {
  fen: string;
  black?: boolean;
  last?: Move;
  pin?: boolean;
  marker?: boolean;
  coordinates?: boolean;
};

// The small, read-only diagrams don't need a drag-and-drop provider or 64 live controls.
export const Diagram = memo(function Diagram({ fen, black, last, pin, marker, coordinates }: Props) {
  return (
    <span className={styles.diagram} aria-hidden="true">
      <PositionThumbnail fen={fen} orientation={black ? "black" : "white"} lastMove={last} />
      {coordinates && <>
        <span className={styles.ranks}>{Array.from("87654321", rank => <span key={rank}>{rank}</span>)}</span>
        <span className={styles.files}>{Array.from("abcdefgh", file => <span key={file}>{file}</span>)}</span>
      </>}
      {marker && <span className={styles.marker} />}
      {pin && <span className={styles.pin} />}
    </span>
  );
});
