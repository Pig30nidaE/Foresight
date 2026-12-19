"use client";

import { useId, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Chess, SQUARES, type Move, type Square } from "chess.js";
import { Chessboard } from "react-chessboard";
import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { usePrefersReducedMotion } from "@/shared/hooks/usePrefersReducedMotion";
import { chessBoardTheme } from "@/shared/lib/chessBoardTheme";
import { LabIcon } from "./LabIcon";
import { text } from "./practice";
import styles from "./practice.module.css";
import diagram from "./diagram.module.css";

const pieces = {
  p: text("폰", "pawn"), n: text("나이트", "knight"), b: text("비숍", "bishop"),
  r: text("룩", "rook"), q: text("퀸", "queen"), k: text("킹", "king"),
};

type Props = {
  fen: string;
  last?: Pick<Move, "from" | "to">;
  black: boolean;
  pin?: boolean;
  wrong?: boolean;
  hint?: number;
  expected?: Move;
  onMove?: (move: Move) => boolean;
};

export function PracticeBoard({ fen, last, pin, black, wrong, hint, expected, onMove }: Props) {
  const id = useId();
  const { language } = useSettings();
  const ko = language === "ko";
  const reducedMotion = usePrefersReducedMotion();
  const game = useMemo(() => new Chess(fen), [fen]);
  const [from, setFrom] = useState<Square>();
  const [promotion, setPromotion] = useState<Move[]>();
  const [cursor, setCursor] = useState<number>();
  const board = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ fen, black });
  if (position.fen !== fen || position.black !== black) {
    setPosition({ fen, black });
    setFrom(undefined);
    setPromotion(undefined);
    if (position.black !== black) setCursor(undefined);
  }
  const selected = onMove ? from : undefined;
  const legal = useMemo(() => selected ? game.moves({ square: selected, verbose: true }) : [], [game, selected]);
  const highlights: Record<string, CSSProperties> = {};
  if (last) {
    highlights[last.from] = { backgroundColor: "#f8dcd7" };
    highlights[last.to] = { backgroundColor: wrong ? "#ed9885" : "#f8dcd7" };
  }
  if (hint && expected) {
    highlights[expected.from] = { backgroundColor: "#e3c17b" };
  }
  if (selected) {
    highlights[selected] = { boxShadow: "inset 0 0 0 3px #6d2417", backgroundColor: "#e5c692" };
    for (const move of legal) {
      highlights[move.to] = {
        ...highlights[move.to],
        backgroundImage: move.captured
          ? "radial-gradient(circle, transparent 57%, #25423599 59%)"
          : "radial-gradient(circle, #25423590 17%, transparent 19%)",
      };
    }
  }
  const focus = cursor === undefined ? undefined : SQUARES[cursor];
  if (focus) highlights[focus] = { ...highlights[focus], outline: "3px solid #254235", outlineOffset: -5 };

  function move(source: Square, target: string) {
    if (!onMove || promotion) return false;
    const choices = (source === selected ? legal : game.moves({ square: source, verbose: true })).filter(m => m.to === target);
    setFrom(undefined);
    if (choices.length > 1) {
      setPromotion(choices);
      return false;
    }
    return choices.length > 0 && onMove(choices[0]);
  }

  function select(square: Square) {
    if (!onMove || promotion) return;
    if (game.get(square)?.color === game.turn()) setFrom(selected === square ? undefined : square);
    else if (selected) move(selected, square);
  }

  function closePromotion(choice?: Move) {
    setPromotion(undefined);
    board.current?.focus({ preventScroll: true });
    if (promotion && board.current?.matches(":focus-visible")) {
      setCursor(SQUARES.indexOf(choice?.to ?? promotion[0].from));
    }
    if (choice) onMove?.(choice);
  }

  function keyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (!onMove || promotion || event.ctrlKey || event.altKey || event.metaKey) return;
    const index = cursor ?? (black ? 4 : 60);
    const dir = black ? -1 : 1;
    let next = index;
    switch (event.key) {
      case "ArrowUp": next -= 8 * dir; break;
      case "ArrowDown": next += 8 * dir; break;
      case "ArrowLeft": if (index % 8 !== (black ? 7 : 0)) next -= dir; break;
      case "ArrowRight": if (index % 8 !== (black ? 0 : 7)) next += dir; break;
      case "Enter": case " ": select(SQUARES[index]); break;
      case "Escape": setFrom(undefined); break;
      default: return;
    }
    event.preventDefault();
    if (next >= 0 && next < 64) setCursor(next);
  }

  const focusedPiece = focus && game.get(focus);
  return (
    <div className={styles.board}>
      <div role="group" aria-label={ko ? "체스판. 방향키로 이동, Enter로 선택, Esc로 취소" : "Chessboard. Arrow keys to move, Enter to select, Escape to cancel"}
        ref={board} data-keyboard-board="" tabIndex={onMove && !promotion ? 0 : -1}
        onKeyDown={keyboard} onBlur={() => setCursor(undefined)}
        onFocus={event => { if (event.target === event.currentTarget && event.target.matches(":focus-visible")) setCursor(black ? 4 : 60); }}>
        <Chessboard options={{
          ...chessBoardTheme, id, position: fen, boardOrientation: black ? "black" : "white", squareStyles: highlights,
          allowDrawingArrows: false, showAnimations: !reducedMotion, animationDurationInMs: 160,
          allowDragging: !!onMove && !promotion, canDragPiece: ({ piece }) => piece.pieceType.startsWith(game.turn()),
          onSquareClick: ({ square }) => select(square as Square),
          onPieceDrop: ({ sourceSquare, targetSquare }) => !!targetSquare && move(sourceSquare as Square, targetSquare),
        }} />
        {pin && !selected && <span className={diagram.pin} />}
      </div>
      <span className="sr-only" aria-live="polite">{focus} {focusedPiece && `${focusedPiece.color === "w" ? (ko ? "백" : "White") : (ko ? "흑" : "Black")} ${pieces[focusedPiece.type][language]}`} {selected && `${ko ? "선택" : "Selected"}: ${selected}`}</span>
      {promotion && onMove && <div className={styles.promotion} role="group" aria-label={ko ? "승진 기물" : "Promotion"}
        onKeyDown={event => {
          if (event.key === "Escape") {
            event.preventDefault();
            closePromotion();
          }
          // Arrow keys in the chooser must not rewind the underlying study.
          event.stopPropagation();
        }}>
        {promotion.map((m, index) => <button type="button" autoFocus={index === 0} key={m.promotion} onClick={() => closePromotion(m)}>{pieces[m.promotion!][language]}</button>)}
        <button type="button" onClick={() => closePromotion()}>{ko ? "취소" : "Cancel"}</button>
      </div>}
    </div>
  );
}

export function AnalysisLink({ fen }: { fen: string }) {
  const { language } = useSettings();
  const label = language === "ko" ? "분석에서 열기" : "Open in analysis";
  return <Link className={styles.iconLink} href={`/lab/analysis?fen=${encodeURIComponent(fen)}`} aria-label={label} title={label}><LabIcon name="analysis-link" /></Link>;
}
