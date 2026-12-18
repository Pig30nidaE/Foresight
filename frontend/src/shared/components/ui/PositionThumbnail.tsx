import { memo, type ReactNode } from "react";

const files = "abcdefgh";

/** Render only the occupied squares and highlights in read-only lists. */
function PositionThumbnail({ fen, orientation = "white", lastMove, className, label }: {
  fen: string;
  orientation?: "white" | "black";
  lastMove?: { from: string; to: string };
  className?: string;
  label?: string;
}) {
  const layers: ReactNode[] = [];
  const cell = (square: number) => {
    const index = orientation === "white" ? square : 63 - square;
    return { gridColumn: index % 8 + 1, gridRow: Math.floor(index / 8) + 1 };
  };
  if (lastMove) {
    for (const id of [lastMove.from, lastMove.to]) {
      const index = (8 - Number(id[1])) * 8 + files.indexOf(id[0]);
      layers.push(<span key={id} style={{ ...cell(index), background: "var(--last-move-highlight, #ffdb72aa)" }} />);
    }
  }
  let index = 0;
  for (const symbol of fen.split(" ", 1)[0]) {
    if (symbol === "/") continue;
    if (symbol >= "1" && symbol <= "8") { index += Number(symbol); continue; }
    const piece = symbol.toUpperCase();
    if (!"KQRBNP".includes(piece) || index >= 64) return null;
    const name = (piece === symbol ? "w" : "b") + piece;
    layers.push(<span key={index} style={{ ...cell(index), background: `center / contain no-repeat url(/chess/pieces/${name}.svg)` }} />);
    index++;
  }
  return <div className={className} role={label ? "img" : undefined} aria-label={label} aria-hidden={!label} style={{
    display: "grid", aspectRatio: "1", gridTemplate: "repeat(8, 1fr) / repeat(8, 1fr)",
    background: "repeating-conic-gradient(var(--color-chess-dark) 0 25%, var(--color-chess-light) 0 50%) 0 0 / 25% 25%",
  }}>{layers}</div>;
}

export default memo(PositionThumbnail);
