"use client";

import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight } from "lucide-react";
import { Chessboard } from "react-chessboard";

import ForumBoardAnnotationLayer from "@/features/community/components/ForumBoardAnnotationLayer";
import type { PgnReplayPosition } from "@/features/community/lib/forumChess";
import {
  highlightsToSquareStyles,
  mergeAnnotationsForReplayIndex,
  normalizeBoardAnnotationsFromApi,
} from "@/features/community/lib/forumBoardAnnotations";
import { useTranslation } from "@/shared/lib/i18n";
import { paperBoardSquares } from "@/features/community/lib/forumPaper";
import styles from "./forum-paper.module.css";

export default function ForumPgnReplay({
  positions,
  boardAnnotations,
}: {
  positions: PgnReplayPosition[];
  boardAnnotations?: unknown;
}) {
  const { language, t } = useTranslation();
  const id = useId();
  const ko = language === "ko";
  const [step, setStep] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef<HTMLButtonElement>(null);
  const last = positions.length - 1;
  const index = Math.min(step, last);
  const annBase = useMemo(() => normalizeBoardAnnotationsFromApi(boardAnnotations), [boardAnnotations]);
  const ann = useMemo(() => mergeAnnotationsForReplayIndex(annBase, index), [annBase, index]);
  const squareStyles = useMemo(() => highlightsToSquareStyles(ann.highlights), [ann.highlights]);
  const turns = useMemo(() => {
    const [, color, , , , moveNumber] = positions[0].fen.split(" ");
    const firstNumber = Number(moveNumber) || 1;
    const startBlack = color === "b" ? 1 : 0;
    return Array.from({ length: Math.ceil((last + startBlack) / 2) }, (_, row) => {
      const white = row * 2 + 1 - startBlack;
      return { number: firstNumber + row, white, black: white + 1 };
    });
  }, [positions, last]);

  useEffect(() => {
    const list = listRef.current;
    const active = activeRef.current;
    if (!active || !list) return;
    const visible = list.getBoundingClientRect();
    const target = active.getBoundingClientRect();
    if (target.top < visible.top) list.scrollTop += target.top - visible.top;
    else if (target.bottom > visible.bottom) list.scrollTop += target.bottom - visible.bottom;
  }, [index]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    switch (e.key) {
      case "ArrowLeft": setStep((current) => Math.max(0, current - 1)); break;
      case "ArrowRight": setStep((current) => Math.min(last, current + 1)); break;
      case "Home": setStep(0); break;
      case "End": setStep(last); break;
      default: return;
    }
    e.preventDefault();
  };

  const renderMove = (ply: number, number: number, black: boolean) => {
    if (ply < 1 || ply > last) return null;
    const san = positions[ply].san;
    return (
      <button
        ref={ply === index ? activeRef : undefined}
        type="button"
        className={styles.button}
        aria-current={ply === index ? "step" : undefined}
        aria-label={`${number}${black ? "..." : "."} ${san}`}
        onClick={() => setStep(ply)}
      >
        {san}
      </button>
    );
  };

  return (
    <div className={styles.replay} onKeyDown={onKeyDown} role="group" aria-label={t("forum.replay.title")}>
      <div className={styles.replayBoard}>
        <Chessboard options={{
          id,
          ...paperBoardSquares,
          position: positions[index].fen,
          allowDragging: false,
          showNotation: true,
          squareStyles,
        }} />
        {Object.keys(ann.emojis).length > 0 && <ForumBoardAnnotationLayer annotations={ann} className="z-[1]" />}
      </div>
      <div className={styles.replaySide}>
        <div className={styles.replayControls}>
          <button type="button" aria-disabled={index === 0} aria-label={ko ? "처음 국면" : "First position"} onClick={() => setStep(0)} className={styles.iconButton}><ChevronFirst size={18} aria-hidden /></button>
          <button type="button" aria-disabled={index === 0} aria-label={ko ? "이전 수" : "Previous move"} onClick={() => setStep((current) => Math.max(0, current - 1))} className={styles.iconButton}><ChevronLeft size={18} aria-hidden /></button>
          <span aria-live="polite">{index} / {last}</span>
          <button type="button" aria-disabled={index === last} aria-label={ko ? "다음 수" : "Next move"} onClick={() => setStep((current) => Math.min(last, current + 1))} className={styles.iconButton}><ChevronRight size={18} aria-hidden /></button>
          <button type="button" aria-disabled={index === last} aria-label={ko ? "마지막 국면" : "Last position"} onClick={() => setStep(last)} className={styles.iconButton}><ChevronLast size={18} aria-hidden /></button>
        </div>
        <div ref={listRef} className={styles.moveList}>
          <table aria-label={ko ? "수순" : "Moves"}>
            <thead className="sr-only"><tr><th scope="col">#</th><th scope="col">{t("forum.editor.white")}</th><th scope="col">{t("forum.editor.black")}</th></tr></thead>
            <tbody>
              {turns.map(({ number, white, black }) => (
                <tr key={number}>
                  <th scope="row">{number}.</th>
                  <td>{renderMove(white, number, false)}</td>
                  <td>{renderMove(black, number, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
