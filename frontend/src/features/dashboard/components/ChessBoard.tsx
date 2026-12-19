"use client";

import { useId, useMemo } from "react";
import { Chessboard } from "react-chessboard";
import { usePrefersReducedMotion } from "@/shared/hooks/usePrefersReducedMotion";
import { chessBoardTheme } from "@/shared/lib/chessBoardTheme";
import { useTranslation } from "@/shared/lib/i18n";

export type ArrowShape = { startSquare: string; endSquare: string; color: string };

interface ChessBoardProps {
  fen: string;
  size?: number;
  lastMove?: { from: string; to: string };
  orientation?: "white" | "black";
  arrows?: ArrowShape[];
  shared?: boolean;
}

export default function ChessBoard({
  fen,
  size = 600,
  lastMove,
  orientation = "white",
  arrows,
  shared = false,
}: ChessBoardProps) {
  const id = useId();
  const reduced = usePrefersReducedMotion();
  const { t } = useTranslation();
  const squareStyles = useMemo(() => {
    if (!lastMove) return {};
    const highlight = { backgroundColor: "#f8dcd7" };
    return {
      [lastMove.from]: highlight,
      [lastMove.to]: shared ? { backgroundColor: "#7a582f", boxShadow: "inset 0 0 0 3px #6d2417" } : highlight,
    };
  }, [lastMove, shared]);

  return (
    <div style={{ width: "100%", maxWidth: size, aspectRatio: "1", borderRadius: shared ? 0 : 5, overflow: "hidden" }}
      role="img" aria-label={`${t("ga.board")} · ${lastMove ? `${lastMove.from}–${lastMove.to} · ` : ""}${fen}`}>
      <Chessboard
        options={{
          ...chessBoardTheme,
          id: `review-${id}`,
          position: fen,
          allowDragging: false,
          animationDurationInMs: 220,
          showAnimations: !reduced && !shared,
          boardOrientation: orientation,
          alphaNotationStyle: { fontSize: "clamp(9px, 1.8cqw, 11px)", fontWeight: 500, bottom: 1, right: 4 },
          numericNotationStyle: { fontSize: "clamp(9px, 1.8cqw, 11px)", fontWeight: 500, top: 2, left: 4 },
          squareStyles,
          arrows,
          allowDrawingArrows: false,
        }}
      />
    </div>
  );
}
