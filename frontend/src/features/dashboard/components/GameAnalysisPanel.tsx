"use client";

import { useEffect, useEffectEvent, useId, useMemo, useRef, useState } from "react";
import type { BothPlayersAnalysis, Platform, ReviewLine, TimeClass } from "@/shared/types";
import { useTranslation } from "@/shared/lib/i18n";
import ReviewBoard from "./review/ReviewBoard";
import { Icon } from "./review/ReviewElements";
import ReviewSummary from "./review/ReviewSummary";
import ReviewMoves, { type Replay } from "./review/ReviewMoves";
import SharePosition from "./review/SharePosition";
import EngineDetails from "./review/EngineDetails";
import { matches, matchInfo, variation, type Filter, type Side } from "./review/position";
import styles from "./review/review.module.css";

interface ReviewProps {
  data: BothPlayersAnalysis;
  boardOrientation: Side;
  onClose: () => void;
  pgn?: string;
  platform?: Platform;
  timeClass?: TimeClass;
}

export default function GameAnalysisPanel({ data, boardOrientation, onClose, pgn = "", platform, timeClass }: ReviewProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const [index, setIndex] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [showMoves, setShowMoves] = useState(false);
  const [overlay, setOverlay] = useState<"share" | "details" | null>(null);
  const [replay, setReplay] = useState<{ uci: string; ply: number } | null>(null);
  const panel = useRef<HTMLElement>(null);
  const id = useId();
  const info = useMemo(() => matchInfo(pgn), [pgn]);
  const moves = useMemo(() => [...data.white_analysis.analyzed_moves, ...data.black_analysis.analyzed_moves].sort((a, b) => a.halfmove - b.halfmove),
    [data.white_analysis.analyzed_moves, data.black_analysis.analyzed_moves]);
  const last = moves.length - 1;
  const selectedIndex = Math.max(0, Math.min(index, last));
  const selected = moves[selectedIndex];
  const line = replay && selected?.top_moves.find((candidate) => candidate.uci === replay.uci);
  const positions = useMemo(() => line && variation(selected.fen_before, line), [selected, line]);
  const variationState: Replay | null = replay && line && positions
    ? { line, positions, ply: Math.min(replay.ply, line.pv.length) } : null;
  const nextKey = moves.findIndex((move, n) => n > selectedIndex && (move.tier === "brilliant" || move.tier === "great"
    || move.tier === "mistake" || move.tier === "miss" || move.tier === "blunder"));

  function selectMove(next: number, grade: Filter = "all") {
    setIndex(Math.max(0, Math.min(next, last)));
    setReplay(null);
    setFilter(grade);
  }

  function selectFilter(grade: Filter) {
    const first = moves.findIndex((move) => matches(move, grade));
    selectMove(first < 0 || matches(selected, grade) ? selectedIndex : first, grade);
    setShowMoves(true);
  }

  function selectLine(candidate: ReviewLine | null) {
    setReplay(candidate ? { uci: candidate.uci, ply: 0 } : null);
    setOverlay(null);
    setShowMoves(true);
  }

  function navigate(next: number) {
    if (variationState) setReplay({ uci: variationState.line.uci, ply: Math.max(0, Math.min(next, variationState.line.pv.length)) });
    else selectMove(next);
  }

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (overlay || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
    const target = event.target;
    if (target instanceof HTMLElement && target !== document.body && target !== document.documentElement) {
      if (!panel.current?.contains(target) || target.closest("input,select,textarea,[contenteditable],[role=tablist]")) return;
    }
    const value = variationState?.ply ?? selectedIndex;
    switch (event.key) {
      case "ArrowLeft": navigate(value - 1); break;
      case "ArrowRight": navigate(value + 1); break;
      case "Home": navigate(0); break;
      case "End": navigate(variationState?.line.pv.length ?? last); break;
      case "Escape": if (replay) selectLine(null); else return; break;
      default: return;
    }
    event.preventDefault();
  });
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => onKey(event);
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  }, []);

  const opening = [data.opening?.name, data.opening?.eco].filter(Boolean).join(" · ");
  const control = [timeClass && t(`dh.tc.${timeClass}`), info.control].filter(Boolean).join("  ");
  const platformName = platform === "chess.com" ? "Chess.com" : platform === "lichess" ? "Lichess" : null;
  const tab = showMoves ? 1 : 0;
  function changeTab(movesTab: boolean) {
    if (!movesTab) setReplay(null);
    setShowMoves(movesTab);
  }

  return (
    <section className={styles.review} ref={panel}>
      <header className={styles.heading}>
        <button type="button" onClick={onClose} title={t("ga.close")}><Icon name="back" />{en ? "Records" : "전적 검색"}</button>
        <h1>{en ? "Game review" : "게임 분석"}</h1>
        {opening && <p title={opening}>{opening}</p>}
        <div className={styles.metadata}>
          {data.phase === "preview" && <strong>{t("review.previewResult")}</strong>}
          {platformName && <span>{platformName}</span>}
          {timeClass === "blitz" && <Icon name="blitz" />}
          {control && <span>{control}</span>}
          {info.date && <span>{info.date}</span>}
        </div>
      </header>
      <div className={styles.workspace}>
        <ReviewBoard data={data} info={info} orientation={boardOrientation} moves={moves} index={selectedIndex}
          replay={variationState} nextKey={nextKey} onGo={navigate} onDetails={() => setOverlay("details")} onShare={() => setOverlay("share")} />
        <div className={styles.divider} />
        <div className={styles.side}>
          <div className={styles.tabs} role="tablist" aria-label={t("ga.title")} onKeyDown={(event) => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - tab;
            changeTab(next === 1);
            event.currentTarget.querySelectorAll("button")[next].focus();
          }}>
            {[en ? "Summary" : "요약", t("ga.movesList")].map((label, i) => (
              <button type="button" key={i} role="tab" id={`${id}-${i}`} aria-selected={tab === i} tabIndex={i === tab ? 0 : -1}
                aria-controls={`${id}-panel`} onClick={() => changeTab(i === 1)}>{label}</button>
            ))}
          </div>
          <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${tab}`}>
            {replay && !variationState && <p role="alert" className="mt-2 text-sm text-chess-loss">{t("review.lineUnavailable")}</p>}
            {showMoves ? (
              <ReviewMoves data={data} moves={moves} index={selectedIndex} filter={filter} replay={variationState} onLine={selectLine}
                onPly={navigate} onSelect={selectMove} onFilter={selectFilter} onShare={() => setOverlay("share")} />
            ) : <ReviewSummary data={data} moves={moves} index={selectedIndex} onSelect={selectMove} onFilter={selectFilter} />}
          </div>
        </div>
      </div>
      {overlay === "details" && <EngineDetails data={data} move={selected} line={variationState?.line} onLine={selectLine} onClose={() => setOverlay(null)} />}
      {overlay === "share" && selected && <SharePosition data={data} moves={moves} index={selectedIndex} orientation={boardOrientation}
        gameInfo={[control, info.date].filter(Boolean).join("  ·  ")} onClose={() => setOverlay(null)}
        onNotation={() => { setShowMoves(true); setOverlay(null); }} />}
    </section>
  );
}
