"use client";

import { memo, useCallback, useId, useMemo, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { ChartNoAxesCombined, ChevronFirst, ChevronLast, ChevronLeft, ChevronRight } from "lucide-react";
import { Chessboard } from "react-chessboard";
import { chessBoardTheme } from "@/shared/lib/chessBoardTheme";
import { useTranslation } from "@/shared/lib/i18n";
import { highlightsToSquareStyles, mergeAnnotationsForReplayIndex, normalizeBoardAnnotationsFromApi } from "../lib/forumBoardAnnotations";
import { moveLabel } from "../lib/manuscript";
import { analysisHref } from "../lib/forumPaper";
import { observeCurrentMove } from "../lib/observeCurrentMove";
import { focusMoveFromKey, moveFromKey } from "../lib/moveNavigation";
import { variationLine, type PgnReplayPosition } from "../lib/forumChess";
import type { Paper, PaperSummary } from "../api";
import ForumBoardAnnotationLayer from "./ForumBoardAnnotationLayer";
import styles from "./forum-paper.module.css";

type Cursor = { step: number; variation: boolean };
export type ReplayControl = Cursor & { select: (step: number, variation: boolean) => void };

type Props = {
  positions: PgnReplayPosition[];
  pgn?: string | null;
  annotations?: unknown;
  paper?: PaperSummary | Paper | null;
  board?: boolean;
  published?: boolean;
  control?: ReplayControl;
};

const MoveRow = memo(function MoveRow({ row, index, branch, select }: {
  row: PgnReplayPosition[]; index: number; branch: boolean; select: ReplayControl["select"];
}) {
  const ko = useTranslation().language === "ko";
  if (row.length < 2) return null;
  return <div>
    <b>{branch ? (ko ? "대안" : "Alt.") : (ko ? "실전" : "Game")}</b>
    <div onKeyDown={event => {
      const next = focusMoveFromKey(event, 0);
      if (next !== undefined) select(next, branch);
    }}>{row.map((_, i) => {
      if (!i) return null;
      const current = i === index;
      return <button key={i} type="button" value={i} tabIndex={i === Math.max(index, 1) ? 0 : -1}
        ref={current ? observeCurrentMove : undefined} aria-current={current ? "step" : undefined}
        aria-label={moveLabel(row, i, true)} onClick={() => select(i, branch)}>{moveLabel(row, i)}</button>;
    })}</div>
  </div>;
});

export default function ForumPgnReplay({ positions, pgn, annotations, paper, board, published, control }: Props) {
  const { language, t } = useTranslation();
  const id = useId();
  const ko = language === "ko";
  const [cursor, setCursor] = useState<Cursor>(() => ({
    step: paper?.ply ?? (board ? positions.length - 1 : 0), variation: false,
  }));
  const { step, variation } = control ?? cursor;
  const manuscript = paper && "notes" in paper ? paper : null;
  const branchFen = positions[manuscript?.variation_ply ?? 0]?.fen;
  const alternative = useMemo(() => variationLine(branchFen, manuscript?.variation), [branchFen, manuscript?.variation]);
  const alt = variation && alternative && alternative.length > 1;
  const line = alt ? alternative : positions;
  const last = line.length - 1;
  const index = Math.min(step, last);
  const fen = line[index].fen;
  const annBase = useMemo(() => normalizeBoardAnnotationsFromApi(annotations), [annotations]);
  const ann = useMemo(() => mergeAnnotationsForReplayIndex(annBase, alt ? -1 : index), [annBase, alt, index]);
  const squareStyles = useMemo(() => {
    const styles = highlightsToSquareStyles(ann.highlights);
    const { from, to } = line[index];
    if (from && !styles[from]) styles[from] = { backgroundColor: "var(--color-chess-highlight)" };
    if (to) styles[to] = { ...styles[to], boxShadow: "inset 0 0 0 2px var(--color-chess-accent)" };
    return styles;
  }, [ann.highlights, line, index]);
  const note = !alt && manuscript?.notes[index];
  const analysisLabel = ko ? "분석에서 열기" : "Open in analysis";
  const analyze = <Link className={styles.iconButton} href={analysisHref(fen, published && !alt ? pgn : null, index)} title={analysisLabel} aria-label={analysisLabel}><ChartNoAxesCombined size={19} aria-hidden /></Link>;

  const onSelect = control?.select;
  const select = useCallback((target: number, branch = Boolean(alt)) => {
    if (onSelect) onSelect(target, branch);
    else setCursor({ step: target, variation: branch });
  }, [alt, onSelect]);
  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const next = moveFromKey(e, index, last);
    if (next !== undefined) select(next);
  }
  const black = fen.split(" ")[1] === "b";
  const turn = black ? (ko ? "흑 차례" : "Black to move") : (ko ? "백 차례" : "White to move");
  return (
    <div role="group" tabIndex={0} aria-label={t("forum.replay.title")} onKeyDown={onKeyDown}>
      {!board && <div className={styles.turn} data-side={black ? "b" : "w"}><span aria-live="polite">{turn}</span>{analyze}</div>}
      <div className={styles.diagram}>
        <Chessboard options={{ ...chessBoardTheme, id, position: fen, allowDragging: false, allowDrawingArrows: false, showNotation: true, squareStyles }} />
        {Object.keys(ann.emojis).length > 0 && <ForumBoardAnnotationLayer annotations={ann} className="z-[1]" />}
      </div>
      {board && <div className={styles.caption}><span>{paper?.opening || turn}{index > 0 && `　/　${moveLabel(line, index, true)}`}</span>{analyze}</div>}
      {(positions.length > 1 || alternative?.length) ? <div className={styles.moves}>
        <MoveRow row={positions} index={alt ? -1 : index} branch={false} select={select} />
        {alternative && alternative.length > 1 && <MoveRow row={alternative} index={alt ? index : -1} branch select={select} />}
      </div> : null}
      {note && <p className={styles.note}>{note}</p>}
      {pgn && <details className={styles.rawPgn}>
        <summary>{t("forum.replay.rawPgn")}</summary>
        {last > 0 && <div className={styles.actions}>
          <button type="button" className={styles.iconButton} disabled={!index} aria-label={ko ? "처음 국면" : "First position"} onClick={() => select(0)}><ChevronFirst size={18} /></button>
          <button type="button" className={styles.iconButton} disabled={!index} aria-label={ko ? "이전 수" : "Previous move"} onClick={() => select(index - 1)}><ChevronLeft size={18} /></button>
          <span aria-live="polite">{index} / {last}</span>
          <button type="button" className={styles.iconButton} disabled={index === last} aria-label={ko ? "다음 수" : "Next move"} onClick={() => select(index + 1)}><ChevronRight size={18} /></button>
          <button type="button" className={styles.iconButton} disabled={index === last} aria-label={ko ? "마지막 국면" : "Last position"} onClick={() => select(last)}><ChevronLast size={18} /></button>
        </div>}
        <pre>{pgn}</pre>
      </details>}
    </div>
  );
}
