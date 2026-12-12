"use client";

import { useId, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { Chess, SQUARES, type Square } from "chess.js";
import { Chessboard } from "react-chessboard";
import { checkedKing, inspectSquare } from "./board-lens.mjs";
import KingMark from "./KingMark";
import type { VariationMove } from "./variations.mjs";
import styles from "./analysis-board.module.css";

type Props = {
  id: string;
  fen: string;
  nextMove?: VariationMove;
  nextLabel: string;
  lastMove?: VariationMove;
  playedMove?: VariationMove;
  focusSquares?: string[];
  reducedMotion: boolean;
  onInspect: () => void;
  children: ReactNode;
};

const pieceNames = { p: "폰", n: "나이트", b: "비숍", r: "룩", q: "퀸", k: "킹" };

function arrowPath(move: VariationMove) {
  const point = (square: string) => ({ x: (square.charCodeAt(0) - 97) * 12.5 + 6.25, y: (8 - Number(square[1])) * 12.5 + 6.25 });
  const start = point(move.from);
  const end = point(move.to);
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  if (!((Math.abs(dx) === 25 && Math.abs(dy) === 12.5) || (Math.abs(dx) === 12.5 && Math.abs(dy) === 25))) return `M ${start.x} ${start.y} L ${end.x} ${end.y}`;
  const corner = Math.abs(dx) > Math.abs(dy) ? { x: end.x, y: start.y } : { x: start.x, y: end.y };
  const before = { x: corner.x - Math.sign(corner.x - start.x) * 3, y: corner.y - Math.sign(corner.y - start.y) * 3 };
  const after = { x: corner.x + Math.sign(end.x - corner.x) * 3, y: corner.y + Math.sign(end.y - corner.y) * 3 };
  return `M ${start.x} ${start.y} L ${before.x} ${before.y} Q ${corner.x} ${corner.y} ${after.x} ${after.y} L ${end.x} ${end.y}`;
}

export default function AnalysisBoard({ id, fen, nextMove, nextLabel, lastMove, playedMove, focusSquares = [], reducedMotion, onInspect, children }: Props) {
  const chess = useMemo(() => new Chess(fen), [fen]);
  const [inspection, setInspection] = useState<{ fen: string; square: Square } | null>(null);
  if (inspection && inspection.fen !== fen) setInspection(null);
  const selected = inspection?.fen === fen ? inspection.square : null;
  const lens = useMemo(() => selected ? inspectSquare(chess, selected) : null, [chess, selected]);
  const marker = useId().replace(/:/g, "");
  const king = useMemo(() => checkedKing(chess), [chess]);
  const squareStyles = useMemo(() => ({
    ...(lastMove && { [lastMove.from]: { backgroundColor: "#668b8b" }, [lastMove.to]: { backgroundColor: "#80a3a0" } }),
    ...(king?.mate && { [king.square]: { backgroundColor: "var(--mate-square)" } }),
  }), [lastMove, king]);
  const distinctPlayed = playedMove && (!nextMove || playedMove.uci !== nextMove.uci) ? playedMove : undefined;
  const description = lens?.piece
    ? `${selected} ${pieceNames[lens.piece.type]} · 합법 수 ${lens.legal.length}개 · 공격 ${lens.attacks.length}칸 · 수비 ${lens.defended.length}칸`
    : "기물을 선택하면 이동·공격·수비가 표시됩니다.";

  function select(square: Square) {
    onInspect();
    setInspection(selected === square ? null : { fen, square });
  }

  function navigate(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const offsets: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 };
    const offset = offsets[event.key];
    if (offset === undefined) return;
    event.preventDefault();
    const column = index % 8;
    if ((offset === -1 && column === 0) || (offset === 1 && column === 7)) return;
    const target = event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(`[data-index="${index + offset}"]`);
    target?.focus();
  }

  return <section className={styles.analysis} aria-label="체스 수순 분석 보드">
    <div className={styles.toolbar}>
      {children}
      <div className={styles.legend} aria-hidden="true">
        <i title="합법 수" /><i title="공격" /><i title="수비" />
      </div>
    </div>
    <div className={styles.board}>
      <Chessboard options={{ id, position: fen, boardOrientation: "white", allowDragging: false, allowDrawingArrows: false,
        showNotation: false, showAnimations: !reducedMotion, animationDurationInMs: 210,
        boardStyle: { width: "100%", aspectRatio: "1" }, lightSquareStyle: { backgroundColor: "#d7d0bf" },
        darkSquareStyle: { backgroundColor: "#718474" }, squareStyles }} />
      <div className={styles.squares} role="group" aria-label="칸 선택. 방향키로 이동하고 Enter 또는 스페이스로 선택">
        {SQUARES.map((square, index) => {
          const piece = chess.get(square);
          const legal = lens?.legal.includes(square);
          const capture = legal && lens?.captures.includes(square);
          const attack = lens?.attacks.includes(square);
          const defended = lens?.defended.includes(square);
          const labels = [square, piece ? `${piece.color === "w" ? "백" : "흑"} ${pieceNames[piece.type]}` : "빈 칸",
            capture ? "잡기 가능" : legal ? "이동 가능" : "", attack ? "공격 영역" : defended ? "수비 중" : "",
            king?.square === square ? king.mate ? "체크메이트" : "체크" : "", focusSquares.includes(square) ? "주목 칸" : ""].filter(Boolean).join(", ");
          return <button type="button" key={square} data-index={index} tabIndex={square === (selected ?? "a8") ? 0 : -1}
            aria-label={labels} title={labels} aria-pressed={square === selected} className={[styles.square, legal && styles.legal,
              capture && styles.capture, attack && styles.attack, defended && styles.defended,
              focusSquares.includes(square) && styles.focus].filter(Boolean).join(" ")}
            onClick={() => select(square)} onKeyDown={(event) => navigate(event, index)}>
            {king?.square === square && <KingMark mate={king.mate} square={square} />}
          </button>;
        })}
      </div>
      <svg className={styles.arrows} viewBox="0 0 100 100" aria-hidden="true">
        <defs>
          <marker id={`${marker}-candidate`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M 0 0 L 10 5 L 0 10 Z" fill="#8ed3ff" /></marker>
          <marker id={`${marker}-played`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M 0 0 L 10 5 L 0 10 Z" fill="#f5bd74" /></marker>
        </defs>
        {!lens && distinctPlayed && <path d={arrowPath(distinctPlayed)} className={styles.playedArrow} markerEnd={`url(#${marker}-played)`} />}
        {!lens && nextMove && <path d={arrowPath(nextMove)} className={styles.candidateArrow} markerEnd={`url(#${marker}-candidate)`} />}
      </svg>
    </div>
    <p className="sr-only" aria-live="polite">
      {description}
      {nextMove && ` · ${nextLabel} ${nextMove.san}`}
      {distinctPlayed && ` · 실제 ${distinctPlayed.san}`}
      {king && (king.mate ? " · 체크메이트" : " · 체크")}
    </p>
  </section>;
}
