"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ArrowRight, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { useTranslation } from "@/shared/lib/i18n";
import type { GameResult, PlayerProfile } from "@/shared/types";
import { useAnalysisQueue } from "../contexts/AnalysisQueueContext";
import { dashboardHref, winRate, type RecordRow, type RecordSummary, type Side, type TimeFilter } from "../records";
import { useReviewedGames } from "../usePlayerRecords";
import GameRecord from "./GameRecord";
import { Score } from "./RecordStatistics";
import styles from "../records.module.css";

const pageSize = 6;

interface HistoryProps {
  profile: PlayerProfile;
  control: TimeFilter;
  rows: RecordRow[];
  stats: RecordSummary;
  focusIndex: number;
  pinned?: RecordRow;
  hasMore: boolean;
  loadingMore: boolean;
  loadMore: () => Promise<boolean>;
}

export default function GameHistorySection({ profile, control, rows, stats, focusIndex, pinned, hasMore, loadingMore, loadMore }: HistoryProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const { username, platform } = profile;
  const queue = useAnalysisQueue();
  const { stockfishDepth } = useSettings();
  const reviewed = useReviewedGames(platform, username, rows, pinned?.game.game_id);
  const [side, setSide] = useState<Side | "all">("all");
  const [outcome, setOutcome] = useState<GameResult | "all">("all");
  const [page, setPage] = useState(focusIndex < 0 ? 0 : Math.floor(focusIndex / pageSize));
  const heading = useRef<HTMLDivElement>(null);
  const navigation = useRef(0);
  const filtered = side === "all" && outcome === "all" ? rows : rows.filter((row) =>
    (outcome === "all" || row.game.result === outcome) && (side === "all" || row.side === side));
  const pageCount = Math.ceil(filtered.length / pageSize);
  const activePage = Math.max(0, Math.min(page, pageCount - 1));
  const visible = filtered.slice(activePage * pageSize, (activePage + 1) * pageSize);
  const { recent, total } = stats;

  function accuracyFor({ game, side }: RecordRow) {
    const local = queue.getItem(platform, game.game_id, stockfishDepth, game.pgn);
    const persisted = reviewed.get(game.game_id);
    const analysis = local?.status === "complete" ? local.result?.[`${side}_analysis`] : null;
    return analysis?.accuracy ?? (persisted?.color === side ? persisted.accuracy : null) ?? game.accuracy;
  }

  let accuracySum = 0;
  let measured = 0;
  for (const row of recent) {
    const accuracy = accuracyFor(row);
    if (accuracy == null) continue;
    accuracySum += accuracy;
    measured++;
  }
  const average = measured ? `${(accuracySum / measured).toFixed(1)}%` : "—";
  const coverage = en ? `Accuracy available for ${measured} of ${recent.length} games` : `${recent.length}경기 중 ${measured}경기 정확도 제공`;
  const rate = winRate(total);

  function record(row: RecordRow) {
    const { game } = row;
    return <GameRecord key={game.game_id} row={row} focused={pinned === row || rows[focusIndex] === row} username={username}
      accuracy={accuracyFor(row)} reviewed={!!(reviewed.has(game.game_id) || queue.getItem(platform, game.game_id, stockfishDepth, game.pgn)?.result)} />;
  }

  function selectPage(index: number) {
    navigation.current++;
    setPage(index);
  }

  function goToPage(index: number) {
    selectPage(index);
    heading.current?.scrollIntoView({ block: "nearest" });
  }

  async function loadOlder() {
    const started = navigation.current;
    // Keep the new rows, but don't override a newer filter or page selection.
    if (await loadMore() && navigation.current === started) {
      goToPage(Math.floor(filtered.length / pageSize));
    }
  }

  const empty = platform === "chess.com" && control === "classical"
    ? (en ? "Chess.com has no separate classical rating. Try Rapid." : "Chess.com은 클래시컬을 따로 분류하지 않습니다. 래피드를 선택해 주세요.")
    : rows.length ? (en ? "No games match these filters." : "조건에 맞는 대국이 없습니다.") : t("gh.noGamesPeriod");

  return <section className={styles.games}>
    <div className={styles.summary}>
      <div className={styles.scoreBlock}>
        <span className={styles.rate} aria-label={`${t("gh.summary.winRate")} ${rate}`}
          style={{ background: `conic-gradient(var(--record-win-bar) ${recent.length ? rate : "0%"}, var(--color-chess-border) 0)` }}>
          <span>{rate}</span>
        </span>
        <div><Score counts={total} />
          <small>{en ? `Last ${recent.length} games` : `최근 ${recent.length}경기`}</small></div>
      </div>
      <div className={styles.average} title={coverage}>
        <small>{en ? "Avg. accuracy" : "평균 정확도"}</small>
        <strong aria-label={`${average} · ${coverage}`}>{average}</strong>
      </div>
      <div className={styles.form}>
        <small>{en ? "Recent form" : "최근 흐름"}</small>
        <ol>{recent.map((_, i) => {
          const { game } = recent[recent.length - 1 - i];
          const title = `${t(`gh.card.${game.result}`)} · ${game.white} vs ${game.black}`;
          return <li key={game.game_id} data-result={game.result} title={title}><span className="sr-only">{title}</span></li>;
        })}</ol>
      </div>
    </div>
    {pinned && <ol>{record(pinned)}</ol>}
    <div ref={heading} className={styles.listHeader}>
      <h2>{en ? "Game history" : "대국 기록"}</h2>
      <div>
        <label>
          <select aria-label={en ? "Result" : "대국 결과"} value={outcome}
            onChange={(e) => { setOutcome(e.target.value as typeof outcome); selectPage(0); }}>
            <option value="all">{en ? "All results" : "전체 결과"}</option>
            {(["win", "draw", "loss"] as const).map((value) => <option key={value} value={value}>{t(`gh.card.${value}`)}</option>)}
          </select><ChevronDown size={14} />
        </label>
        <label>
          <select aria-label={en ? "Player color" : "플레이어 진영"} value={side}
            onChange={(e) => { setSide(e.target.value as typeof side); selectPage(0); }}>
            <option value="all">{en ? "Both sides" : "모든 진영"}</option>
            <option value="white">{t("gh.card.white")}</option>
            <option value="black">{t("gh.card.black")}</option>
          </select><ChevronDown size={14} />
        </label>
      </div>
    </div>
    {visible.length ? <ol>
      {visible.map(record)}
    </ol> : <p role="status" className={styles.emptyRow}>{empty}</p>}
    {(pageCount > 1 || hasMore) && <nav className={styles.pagination} aria-label={en ? "Game pages" : "대국 페이지"}>
      <span>{t("dh.gamesLoaded").replace("{n}", String(filtered.length))}</span>
      {pageCount > 1 && <div>
        <button type="button" aria-label={en ? "Previous page" : "이전 페이지"} disabled={!activePage} onClick={() => goToPage(activePage - 1)}>
          <ChevronLeft size={16} />
        </button>
        <span aria-live="polite">{activePage + 1} / {pageCount}</span>
        <button type="button" aria-label={en ? "Next page" : "다음 페이지"} disabled={activePage + 1 >= pageCount}
          onClick={() => goToPage(activePage + 1)}><ChevronRight size={16} /></button>
      </div>}
      {hasMore && <button type="button" disabled={loadingMore} onClick={loadOlder}>
        {loadingMore ? t("dh.loading") : t("gh.btn.loadMore")}
      </button>}
    </nav>}
    {control !== "all" && <div className={styles.reset}>
      <span>{t(`dh.tc.${control}`)}{en ? " games only" : " 경기만 표시 중"}</span>
      <Link href={dashboardHref(platform, username)}>{en ? "All games" : "전체 대국 보기"}<ArrowRight size={16} /></Link>
    </div>}
  </section>;
}
