"use client";

import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Chessboard } from "react-chessboard";
import { extractSummaryLines, validateVariation, type VariationMove } from "./variations.mjs";
import styles from "./variation-board.module.css";

type Props = {
  rootFen: string;
  summaries: { attempt: number; text: string }[];
  selectedMove?: string;
  color: "white" | "black";
  boardId: string;
  follow: boolean;
};
type Line = { id: string; label: string; moves: VariationMove[]; kind: "summary" | "played"; excerpt?: string };
type Playback = { id: string | null; step: number; mode: "follow" | "play" | "pause" };
const motionQuery = "(prefers-reduced-motion: reduce)";
const reducedMotion = () => window.matchMedia(motionQuery).matches;
const serverMotion = () => true;
function watchMotion(onChange: () => void) {
  const media = window.matchMedia(motionQuery);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

function effectOf(san: string) {
  const effects = [];
  if (san.includes("x")) effects.push("잡기");
  if (san.includes("=")) effects.push("승격");
  if (san.startsWith("O-O")) effects.push("캐슬링");
  if (san.endsWith("#")) effects.push("체크메이트");
  else if (san.endsWith("+")) effects.push("체크");
  return effects.join(" · ");
}

function point(square: string, orientation: Props["color"]) {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square[1]) - 1;
  return orientation === "white"
    ? { x: file * 12.5 + 6.25, y: (7 - rank) * 12.5 + 6.25 }
    : { x: (7 - file) * 12.5 + 6.25, y: rank * 12.5 + 6.25 };
}

function arrowPath(move: VariationMove, orientation: Props["color"]) {
  const start = point(move.from, orientation);
  const end = point(move.to, orientation);
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const knight = (Math.abs(dx) === 25 && Math.abs(dy) === 12.5) || (Math.abs(dx) === 12.5 && Math.abs(dy) === 25);
  if (!knight) return `M ${start.x} ${start.y} L ${end.x} ${end.y}`;
  // Follow the long leg first, rounding the turn instead of drawing a sharp elbow.
  const corner = Math.abs(dx) > Math.abs(dy) ? { x: end.x, y: start.y } : { x: start.x, y: end.y };
  const before = { x: corner.x - Math.sign(corner.x - start.x) * 3, y: corner.y - Math.sign(corner.y - start.y) * 3 };
  const after = { x: corner.x + Math.sign(end.x - corner.x) * 3, y: corner.y + Math.sign(end.y - corner.y) * 3 };
  return `M ${start.x} ${start.y} L ${before.x} ${before.y} Q ${corner.x} ${corner.y} ${after.x} ${after.y} L ${end.x} ${end.y}`;
}

export default function VariationBoard({ rootFen, summaries, selectedMove, color, boardId, follow }: Props) {
  const lines = useMemo(() => {
    const result: Line[] = [];
    const counts = new Map<number, number>();
    for (const line of extractSummaryLines(rootFen, summaries)) {
      const index = (counts.get(line.attempt) || 0) + 1;
      counts.set(line.attempt, index);
      result.push({ id: `summary-${line.attempt}-${index}`, label: `시도 ${line.attempt} · 후보 ${index}`, moves: line.moves, kind: "summary", excerpt: line.excerpt });
    }
    const played = selectedMove ? validateVariation(rootFen, [selectedMove]) : [];
    if (played.length) result.push({ id: "played", label: "실제 둔 수", moves: played, kind: "played" });
    return result;
  }, [rootFen, summaries, selectedMove]);
  const reduced = useSyncExternalStore(watchMotion, reducedMotion, serverMotion);
  const [cursor, setCursor] = useState<Playback>({ id: null, step: 0, mode: "follow" });
  const found = lines.findIndex((item) => item.id === cursor.id);
  const index = Math.max(0, found);
  const line = lines[index];
  const id = line?.id;
  const length = line?.moves.length ?? 0;
  const step = found < 0 ? 0 : Math.min(cursor.step, length);
  const lastMove = step ? line.moves[step - 1] : undefined;
  const nextMove = line?.moves[step];
  const position = lastMove?.fen ?? rootFen;
  const nextCandidate = lines[index + 1]?.kind === "summary" ? lines[index + 1].id : null;
  const following = cursor.mode === "follow" && follow && !reduced;
  const running = !!id && (following || cursor.mode === "play") && (step < length || (following && !!nextCandidate));
  const markerId = `${boardId}-arrowhead`;
  const result = lastMove && effectOf(lastMove.san);
  useEffect(() => {
    if (!running || !id) return;
    // Use scalar dependencies: unrelated SSE text must not restart the clock.
    const timer = window.setTimeout(() => {
      if (step < length) setCursor({ id, step: step + 1, mode: cursor.mode });
      else if (nextCandidate) setCursor({ id: nextCandidate, step: 0, mode: "follow" });
    }, step === length ? 1600 : 950);
    return () => window.clearTimeout(timer);
  }, [running, id, step, length, nextCandidate, cursor.mode]);

  const seek = (nextStep: number) => id && setCursor({ id, step: nextStep, mode: "pause" });
  const fullmove = Number(rootFen.split(" ")[5]);
  const startsWhite = color === "white";
  const notation = (i: number, san: string) => `${fullmove + Math.floor((i + (startsWhite ? 0 : 1)) / 2)}${(i % 2 === 0) === startsWhite ? "." : "..."} ${san}`;

  return (
    <section className={styles.variation} aria-label="모델의 후보 수 미리보기" id={`${boardId}-variation`}>
      <div className={styles.board}>
        <Chessboard key={id ?? "waiting"} options={{
          id: boardId,
          position,
          boardOrientation: color,
          allowDragging: false,
          allowDrawingArrows: false,
          showAnimations: !reduced,
          animationDurationInMs: 220,
          boardStyle: { width: "100%", aspectRatio: "1" },
          lightSquareStyle: { backgroundColor: "#e7dec6" },
          darkSquareStyle: { backgroundColor: "#879578" },
          squareStyles: lastMove ? {
            [lastMove.from]: { backgroundColor: "#e5c477" },
            [lastMove.to]: { backgroundColor: "#a58946" },
          } : {},
        }} />
        <svg className={styles.arrows} viewBox="0 0 100 100" aria-hidden="true">
          <defs><marker id={markerId} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M 1 1 Q 0 1 0 2 L 0 8 Q 0 9 1 9 L 9 5 Z" fill="context-stroke" /></marker></defs>
          {nextMove && <path d={arrowPath(nextMove, color)} className={line.kind === "played" ? styles.playedArrow : styles.summaryArrow} markerEnd={`url(#${markerId})`} />}
        </svg>
      </div>
      <div className={styles.toolbar}>
        {line ? <>
          <div className={styles.status}><strong>{line.kind === "played" ? "실제 착수 재생" : "공개 요약의 가상 수순"}</strong><span>{step} / {length}수</span></div>
          <div className={styles.tape} aria-label="수순 탐색">
            <button type="button" aria-current={step === 0 ? "step" : undefined} onClick={() => seek(0)}>착수 전</button>
            {line.moves.map((move, i) => <button type="button" key={i} aria-current={step === i + 1 ? "step" : undefined} onClick={() => seek(i + 1)}>
              <small>{line.kind === "played" ? "실제 착수" : i === 0 ? "후보" : i % 2 ? "상대 응수" : "후속 수"}</small>{notation(i, move.san)}
            </button>)}
          </div>
          <p className={styles.detail} aria-live={running ? "off" : "polite"}>
            {lastMove ? `${lastMove.from} → ${lastMove.to}${result ? ` · ${result}` : ""}` : "후보를 두기 전의 배치입니다."}
            {step === length && line.kind === "summary" && (length === 1 ? " · 공개된 응수 없음" : " · 공개된 수순 끝")}
          </p>
          <div className={styles.controls}>
            <button type="button" onClick={() => setCursor({ id: line.id, step: step === length && !running ? 0 : step, mode: running ? "pause" : "play" })}>{running ? "일시정지" : step === length ? "다시 재생" : "수순 재생"}</button>
            <button type="button" disabled={step === 0} onClick={() => seek(step - 1)}>이전 수</button>
            <button type="button" disabled={step === length} onClick={() => seek(step + 1)}>다음 수</button>
            {follow && !reduced && cursor.mode !== "follow" && <button type="button" onClick={() => setCursor({ id: line.id, step, mode: "follow" })}>자동 진행</button>}
          </div>
          {line.kind === "summary" ? <blockquote className={styles.evidence}><small>공개 요약 원문 · {line.label}</small>{line.excerpt}</blockquote>
            : <p className={styles.detail}>기보에 확정된 수입니다. 모델이 공개한 후보 수순과는 구분해 표시합니다.</p>}
          {lines.length > 1 && <div className={styles.choices} aria-label="비교할 수순">
            {lines.map((item) => <button key={item.id} type="button" aria-pressed={item.id === id} onClick={() => setCursor({ id: item.id, step: 0, mode: reduced ? "pause" : "play" })}>
              <span>{item.label}</span><span className={styles.notation}>{item.moves.map((m) => m.san).join(" ")}</span>
            </button>)}
          </div>}
        </> : <p className={styles.detail}>공개 요약에서 재생할 수순이 확인되지 않았습니다.</p>}
      </div>
    </section>
  );
}
