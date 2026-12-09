"use client";

import { useState, useRef, useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { signIn, useSession } from "next-auth/react";
import { useRouter } from "next/navigation";

import { getRecentGamesList } from "../api";
import type { GameSummaryItem } from "../types";
import { getMyAnalyzedGames } from "@/features/user-profile/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import type { Platform, TimeClass } from "@/shared/types";

import { useTranslation, I18nKey } from "@/shared/lib/i18n";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { buildGameAnalysisHref } from "@/shared/lib/gameAnalysisHref";
import { useAnalysisQueue } from "../contexts/AnalysisQueueContext";
import {
  PixelCaretDownGlyph,
  PixelCheckGlyph,
  PixelInboxGlyph,
  PixelPawnGlyph,
  PixelLinkGlyph,
  PixelTargetGlyph,
  PixelWarnGlyph,
  PixelHourglassGlyph,
} from "@/shared/components/ui/PixelGlyphs";

// ─────────────────────────────────────────────
// PGN 파서 유틸
// ─────────────────────────────────────────────
function parsePgnHeader(pgn: string, key: string): string | null {
  const m = pgn.match(new RegExp(`\\[${key} "([^"]+)"\\]`));
  return m ? m[1] : null;
}

function getMoveCount(pgn: string): number | null {
  const m = pgn?.match(/\d+\.\s/g);
  return m ? m.length : null;
}

function getTerminationKey(pgn: string): I18nKey | null {
  const term = parsePgnHeader(pgn, "Termination");
  if (!term) return null;
  const t = term.toLowerCase();
  if (t.includes("checkmate"))        return "term.checkmate";
  if (t.includes("resignation"))      return "term.resignation";
  if (t.includes("time"))             return "term.timeout";
  if (t.includes("stalemate"))        return "term.stalemate";
  if (t.includes("repetition"))       return "term.repetition";
  if (t.includes("insufficient"))     return "term.insufficient";
  if (t.includes("50") || t.includes("fifty")) return "term.fifty";
  if (t.includes("agreed") || t.includes("draw")) return "term.agreed";
  if (t.includes("abandoned"))        return "term.abandoned";
  // lichess  "Normal" 은 그냥 제외
  if (t === "normal")                 return null;
  return null;
}

function getGameLengthLabelKey(moves: number): I18nKey {
  if (moves < 15) return "utils.veryShort";
  if (moves < 25) return "utils.short";
  if (moves < 40) return "utils.mid";
  if (moves < 60) return "utils.long";
  return "utils.veryLong";
}

function getTimeControl(pgn: string, language: "ko" | "en" = "ko"): string | null {
  const tc = parsePgnHeader(pgn, "TimeControl");
  if (!tc || tc === "-") return null;
  // "600+5" → "10min +5s" / "10분 +5초"
  const m = tc.match(/^(\d+)(?:\+(\d+))?$/);
  if (!m) return tc;
  const base = parseInt(m[1]);
  const inc  = m[2] ? parseInt(m[2]) : 0;
  const mins = Math.floor(base / 60);
  const secs = base % 60;
  if (language === "en") {
    const baseStr = mins > 0 ? `${mins}min${secs > 0 ? ` ${secs}s` : ""}` : `${secs}s`;
    return inc > 0 ? `${baseStr} +${inc}s` : baseStr;
  }
  const baseStr = mins > 0 ? `${mins}분${secs > 0 ? ` ${secs}초` : ""}` : `${secs}초`;
  return inc > 0 ? `${baseStr} +${inc}초` : baseStr;
}

// ─────────────────────────────────────────────
// 결과 배지 - 더 시각적으로 개선
// ─────────────────────────────────────────────
function ResultBadge({
  result,
  size = "md",
  t,
}: {
  result: GameSummaryItem["result"];
  size?: "sm" | "md" | "lg";
  t: (key: I18nKey) => string;
}) {
  const map = {
    win: {
      labelKey: "gh.summary.win",
      cls:
        "border border-chess-win/40 bg-chess-win/12 text-chess-win shadow-sm dark:bg-chess-win/16 dark:border-chess-win/35",
    },
    loss: {
      labelKey: "gh.summary.loss",
      cls:
        "border border-chess-loss/40 bg-chess-loss/10 text-chess-loss shadow-sm dark:bg-chess-loss/14 dark:border-chess-loss/35",
    },
    draw: {
      labelKey: "gh.summary.draw",
      cls:
        "border border-amber-600/35 bg-amber-100/80 text-amber-950 shadow-sm dark:bg-amber-950/30 dark:text-amber-200 dark:border-amber-500/35",
    },
  } as const;
  const sz = { sm: "w-7 h-7 text-xs", md: "w-8 h-8 text-sm", lg: "w-10 h-10 text-base" };
  const { labelKey, cls } = map[result];
  return (
    <div className={`inline-flex items-center justify-center rounded-lg font-bold border shadow-sm ${cls} ${sz[size]}`}>
      <span className="w-1.5 h-1.5 rounded-full bg-current" />
      <span className="ml-1 leading-none opacity-100">{t(labelKey as I18nKey)}</span>
    </div>
  );
}

function PlayerColorBadge({ color, className = "w-4 h-4" }: { color: "white" | "black"; className?: string }) {
  if (color === "white") {
    return (
      <div 
        className={`${className} rounded-full shrink-0 shadow-sm border-2 bg-white border-gray-800 dark:border-gray-700`}
        title="White"
        aria-label="White"
      />
    );
  }
  return (
    <div 
      className={`${className} rounded-full shrink-0 shadow-sm border-[2px] bg-gray-800 dark:bg-gray-900 border-white dark:border-gray-400`}
      title="Black"
      aria-label="Black"
    />
  );
}

function toAnalysisUrl(url: string | null, platform: string, gameId: string): string | null {
  if (!url) return null;
  if (platform !== "chess.com") return url;
  if (url.includes("/analysis/game/")) return url;
  const m = url.match(/(\d{6,})/);
  const id = m?.[1] ?? gameId;
  if (!id) return url;
  return `https://www.chess.com/analysis/game/live/${id}/analysis`;
}

// ─────────────────────────────────────────────
// 게임 카드 - 시각적으로 개선 + 게임 분석 기능
// ─────────────────────────────────────────────
function GameCard({
  game,
  username,
  timeClass,
  isPersistedAnalyzed,
}: {
  game: GameSummaryItem;
  username: string;
  timeClass: TimeClass;
  isPersistedAnalyzed: boolean;
}) {
  const { t, language } = useTranslation();
  const { status } = useSession();
  const router = useRouter();
  const { stockfishDepth } = useSettings();
  const queue = useAnalysisQueue();
  const [open, setOpen] = useState(false);

  const queueItem = queue.getItem(game.platform, game.game_id, stockfishDepth, game.pgn);
  const isAnalyzing = queueItem?.status === "queued" || queueItem?.status === "analyzing";
  const canOpenAnalysisWindow = Boolean(queueItem?.result || isPersistedAnalyzed || isAnalyzing);

  useEffect(() => {
    const handleOpenGame = (e: CustomEvent) => {
      const targetGameId = e.detail?.gameId;
      if (targetGameId === game.game_id && !open) {
        setOpen(true);
      }
    };
    window.addEventListener("openGameCard", handleOpenGame as EventListener);
    return () => {
      window.removeEventListener("openGameCard", handleOpenGame as EventListener);
    };
  }, [game.game_id, open]);

  const isWhite = game.white.toLowerCase() === username.toLowerCase();
  const isSignedIn = status === "authenticated";
  const myColorLabel  = isWhite ? t("gh.card.white") : t("gh.card.black");
  const myColor = isWhite ? "white" : "black";
  const oppColor = isWhite ? "black" : "white";
  const opponent = isWhite ? game.black : game.white;

  const myRating  = isWhite ? game.rating_white  : game.rating_black;
  const oppRating = isWhite ? game.rating_black  : game.rating_white;
  const ratingDiff = (myRating != null && oppRating != null) ? myRating - oppRating : null;

  const locale = language === "en" ? "en-US" : "ko-KR";
  const dateStr = game.played_at
    ? new Date(game.played_at).toLocaleDateString(locale, { year: "2-digit", month: "2-digit", day: "2-digit" })
    : "—";
  const timeStr = game.played_at
    ? new Date(game.played_at).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" })
    : "";

  const pgn = game.pgn ?? "";
  const moveCount  = getMoveCount(pgn);
  const terminationKey = getTerminationKey(pgn);
  const timeControl = getTimeControl(pgn, language as "ko" | "en");
  const lengthLabel = moveCount != null ? t(getGameLengthLabelKey(moveCount)) : null;

  const resultColor = {
    win: "text-chess-win",
    loss: "text-chess-loss",
    draw: "text-amber-950 dark:text-amber-300",
  }[game.result];

  const resultLabel = { win: t("gh.card.win"), loss: t("gh.card.loss"), draw: t("gh.card.draw") }[game.result];

  /** 펼침: 단색 틴트 (픽셀 UI — 그라데이션 없음) */
  const resultOpenShell = {
    win:
      "border-2 border-emerald-700/40 dark:border-emerald-500/35 bg-emerald-50/55 dark:bg-emerald-950/22",
    loss:
      "border-2 border-rose-700/40 dark:border-rose-500/35 bg-rose-50/50 dark:bg-rose-950/20",
    draw:
      "border-2 border-amber-700/45 dark:border-amber-500/35 bg-amber-50/60 dark:bg-amber-950/18",
  }[game.result];

  const resultOpenBand = {
    win: "bg-emerald-50/50 dark:bg-emerald-950/18",
    loss: "bg-rose-50/45 dark:bg-rose-950/15",
    draw: "bg-amber-50/55 dark:bg-amber-950/14",
  }[game.result];

  /** 접힘: 종이 카드 + 아주 옅은 결과 악센트 */
  const resultCollapsedAccent = {
    win: "border-l-[2px] border-l-emerald-800/22 dark:border-l-emerald-500/28",
    loss: "border-l-[2px] border-l-rose-800/25 dark:border-l-red-500/28",
    draw: "border-l-[2px] border-l-amber-800/22 dark:border-l-amber-500/28",
  }[game.result];

  const collapsedShell =
    "border-2 border-chess-border/65 dark:border-chess-border/50 " +
    resultCollapsedAccent +
    " bg-chess-bg/95 dark:bg-chess-elevated/14 " +
    "rounded-[var(--pixel-radius)] transition-all hover:brightness-[1.015]";

  return (
    <div
      id={`game-card-${game.game_id}`}
      className={`overflow-hidden transition-all duration-300 rounded-[var(--pixel-radius)] ${
        open ? resultOpenShell : collapsedShell
      }`}
    >
      {/* ── 헤더 ── */}
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((p) => !p)}
        className={`w-full p-3 sm:p-4 transition-all duration-200 text-left ${
          open
            ? "bg-chess-surface/25 dark:bg-chess-elevated/20"
            : "bg-transparent hover:bg-chess-surface/35 dark:hover:bg-chess-elevated/22"
        }`}
      >
        <div className="flex items-center gap-2.5 sm:gap-4">
          <ResultBadge result={game.result} size="lg" t={t} />

          {/* 메인 정보 */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 sm:gap-3 mb-1.5 flex-wrap">
              <span className={`text-base sm:text-lg font-bold ${resultColor}`}>{resultLabel}</span>
              {ratingDiff !== null && (
                <span className={`text-sm sm:text-sm font-semibold px-1.5 sm:px-2 py-0.5 sm:py-1 border-2 bg-chess-bg/60 ${
                  ratingDiff > 0
                    ? "text-chess-win border-chess-win/45 dark:border-chess-win/35"
                    : ratingDiff < 0
                      ? "text-chess-loss border-chess-loss/45 dark:border-chess-loss/35"
                      : "text-chess-primary border-chess-border/65 dark:border-chess-border/50"
                }`}>
                  {ratingDiff > 0 ? "+" : ""}{ratingDiff}
                </span>
              )}
            </div>

            <div className="space-y-0.5 sm:space-y-1 min-w-0">
              <p className="line-clamp-2 text-sm sm:text-base font-semibold text-chess-primary leading-tight sm:truncate sm:line-clamp-none">
                {game.opening_name ?? game.opening_eco ?? t("gh.card.noOpening")}
              </p>
              <div className="flex items-center gap-2 sm:gap-3 text-sm sm:text-sm text-chess-muted flex-wrap">
                <span className="flex items-center gap-1 min-w-0">
                  <PlayerColorBadge color={myColor} />
                  <span className="font-medium text-chess-primary truncate max-w-[min(100%,7.5rem)] sm:max-w-none">{username}</span>
                  {myRating != null && <span className="text-chess-muted hidden sm:inline shrink-0">({myRating})</span>}
                </span>
                <span className="text-chess-muted/55 shrink-0">vs</span>
                <span className="flex items-center gap-1 min-w-0">
                  <PlayerColorBadge color={oppColor} />
                  <span className="font-medium text-chess-primary truncate max-w-[min(100%,7.5rem)] sm:max-w-none">{opponent}</span>
                  {oppRating != null && <span className="text-chess-muted hidden sm:inline shrink-0">({oppRating})</span>}
                </span>
              </div>
            </div>
          </div>

          {/* 우측 정보 */}
          <div className="flex flex-col items-end gap-0.5 sm:gap-1 text-sm shrink-0">
            <div className="text-chess-muted font-medium tabular-nums leading-tight">{dateStr}</div>
            <div className="text-chess-muted/85 text-xs sm:text-sm tabular-nums leading-tight">{timeStr}</div>
          </div>

          <span className={`inline-flex text-chess-muted transition-transform duration-200 shrink-0 ${open ? "rotate-180" : ""}`}>
            <PixelCaretDownGlyph size={14} />
          </span>
        </div>
      </button>

      {/* ── 상세 패널 ── */}
      {open && (
        <div className="border-t border-chess-border/30 dark:border-chess-border/50 bg-chess-surface/30 dark:bg-chess-elevated/20">
          {/* 결과 요약 */}
          <div className={`px-4 sm:px-6 py-3 sm:py-4 border-t border-chess-border/25 ${resultOpenBand}`}>
            <div className="flex items-center justify-between gap-2">
              {/* 나 */}
              <div className="flex items-center gap-2 sm:gap-3 min-w-0">
                <PlayerColorBadge color={myColor} className="w-5 h-5 sm:w-6 sm:h-6" />
                <div className="min-w-0">
                  <p className="text-sm sm:text-base font-bold text-chess-accent truncate">{username}</p>
                  <p className="text-xs sm:text-sm text-chess-muted">{myColorLabel}{myRating != null ? ` · ${myRating}` : ""}</p>
                </div>
              </div>

              {/* 결과 */}
              <div className="text-center shrink-0">
                <span className={`text-xl sm:text-2xl font-bold ${resultColor}`}>{resultLabel}</span>
                {ratingDiff !== null && (
                  <p
                    className={`text-xs sm:text-sm mt-0.5 ${
                      ratingDiff > 0
                        ? "text-chess-win"
                        : ratingDiff < 0
                          ? "text-chess-loss"
                          : "text-chess-primary"
                    }`}
                  >
                    {ratingDiff > 0 ? "+" : ""}{ratingDiff} {t("gh.card.diff")}
                  </p>
                )}
              </div>

              {/* 상대 */}
              <div className="flex items-center gap-2 sm:gap-3 min-w-0">
                <div className="text-right min-w-0">
                  <p className="text-sm sm:text-base font-bold text-chess-primary truncate">{opponent}</p>
                  <p className="text-xs sm:text-sm text-chess-muted">{isWhite ? t("gh.card.black") : t("gh.card.white")}{oppRating != null ? ` · ${oppRating}` : ""}</p>
                </div>
                <PlayerColorBadge color={oppColor} className="w-5 h-5 sm:w-6 sm:h-6" />
              </div>
            </div>
          </div>

          {/* 게임 정보 그리드 */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-4 p-3 sm:p-6">
            {terminationKey && (
              <div className="bg-chess-elevated/70 dark:bg-chess-bg/55 rounded-lg p-2.5 sm:p-3 ring-1 ring-chess-border/25 dark:ring-white/[0.06]">
                <p className="text-xs text-chess-muted mb-1">{t("gh.card.term")}</p>
                <p className="text-xs sm:text-sm font-semibold text-chess-primary">{t(terminationKey)}</p>
              </div>
            )}
            {moveCount != null && (
              <div className="bg-chess-elevated/70 dark:bg-chess-bg/55 rounded-lg p-2.5 sm:p-3 ring-1 ring-chess-border/25 dark:ring-white/[0.06]">
                <p className="text-xs text-chess-muted mb-1">{t("gh.card.movesCount")}</p>
                <p className="text-xs sm:text-sm font-semibold text-chess-primary">{moveCount} {t("gh.card.moves")}</p>
                {lengthLabel && <p className="text-[15px] sm:text-[15px] text-chess-muted/70">({lengthLabel})</p>}
              </div>
            )}
            {timeControl && (
              <div className="bg-chess-elevated/70 dark:bg-chess-bg/55 rounded-lg p-2.5 sm:p-3 ring-1 ring-chess-border/25 dark:ring-white/[0.06]">
                <p className="text-xs text-chess-muted mb-1">{t("gh.card.timeControl")}</p>
                <p className="text-xs sm:text-sm font-semibold text-chess-primary">{timeControl}</p>
              </div>
            )}
            <div className="bg-chess-elevated/70 dark:bg-chess-bg/55 rounded-lg p-2.5 sm:p-3 ring-1 ring-chess-border/25 dark:ring-white/[0.06]">
              <p className="text-xs text-chess-muted mb-1">{t("gh.card.playTime")}</p>
              <p className="text-xs sm:text-sm font-semibold text-chess-primary">{dateStr}</p>
              <p className="text-[15px] sm:text-[15px] text-chess-muted/70">{timeStr}</p>
            </div>
          </div>

          {/* 오프닝 정보 */}
          {game.opening_name && (
            <div className="px-3 sm:px-6 pb-3 sm:pb-4">
              <div className="bg-chess-elevated/60 dark:bg-chess-bg/50 rounded-lg p-3 sm:p-4 ring-1 ring-chess-border/30 dark:ring-white/[0.06]">
                <p className="text-xs text-chess-muted mb-1.5 font-semibold">{t("gh.card.opening")}</p>
                <p className="text-sm sm:text-base text-chess-primary font-medium">{game.opening_name}</p>
                {game.opening_eco && (
                  <p className="text-xs sm:text-sm text-chess-muted mt-1">{t("gh.card.ecoCode")}: {game.opening_eco}</p>
                )}
              </div>
            </div>
          )}

          {/* 외부 링크 */}
          {game.url && (
            <div className="px-3 sm:px-6 pb-3 sm:pb-4">
              <a
                href={toAnalysisUrl(game.url, game.platform, game.game_id) ?? game.url}
                target="_blank"
                rel="noopener noreferrer"
                className="font-pixel pixel-btn inline-flex items-center gap-2 px-4 py-2 bg-chess-accent/15 hover:bg-chess-accent/25 text-chess-accent border-chess-accent/50 font-medium text-sm"
              >
                <PixelLinkGlyph size={14} />
                {t("gh.card.watchLink")} ({game.platform === "chess.com" ? "Chess.com" : "Lichess"})
                <span className="text-xs opacity-70">→</span>
              </a>
            </div>
          )}

          {/* 게임 분석 버튼 */}
          {(game.pgn || canOpenAnalysisWindow) && (
            <div className="px-3 sm:px-6 pb-4 flex flex-col gap-2">
              <button
                type="button"
                onClick={() => {
                  if (!isSignedIn) {
                    void signIn();
                    return;
                  }
                  if (game.pgn && !queueItem?.result && !isAnalyzing) {
                    const label = `${dateStr} ${game.white} vs ${game.black}`;
                    const dashboardHref = `/dashboard?platform=${encodeURIComponent(game.platform)}&username=${encodeURIComponent(username)}&timeClass=${encodeURIComponent(timeClass)}`;
                    queue.enqueue(game.platform, game.game_id, game.pgn, stockfishDepth, label, dashboardHref);
                  }
                  router.push(buildGameAnalysisHref({
                    gameId: game.game_id,
                    platform: game.platform,
                    username,
                    timeClass,
                    depth: stockfishDepth,
                  }));
                }}
                disabled={status === "loading"}
                className="font-pixel pixel-btn w-full inline-flex items-center justify-center gap-2 px-4 py-3 font-medium bg-chess-accent/20 text-chess-accent border-chess-accent/55 disabled:opacity-50"
              >
                {isSignedIn && isAnalyzing ? (
                  <><PixelHourglassGlyph size={16} />{t("gh.btn.openAnalysisWindow")}</>
                ) : !isSignedIn ? (
                  <><PixelTargetGlyph size={16} />{t("gh.btn.signInToAnalyze")}</>
                ) : canOpenAnalysisWindow ? (
                  <><PixelCheckGlyph size={16} />{t("gh.btn.openAnalysisWindow")}</>
                ) : (
                  <><PixelTargetGlyph size={16} />{t("review.freeStart")}</>
                )}
              </button>
              {!isSignedIn && (
                <p className="text-xs text-chess-muted">{t("gh.analyze.loginRequired")}</p>
              )}
              {isSignedIn && isAnalyzing && queueItem && (
                <>
                  <p className="text-xs text-chess-muted">
                    {queueItem.phase === "preview" ? t("review.previewProgress") : queueItem.phase === "refining" ? t("review.refineProgress") : t("gh.analyze.queued")}
                    {queueItem.phase && queueItem.totalMoves > 0 && ` (${queueItem.progress}/${queueItem.totalMoves})`}
                  </p>
                  {queueItem.phase && queueItem.totalMoves > 0 && (
                    <progress className="h-2.5 w-full accent-chess-accent" value={queueItem.progress} max={queueItem.totalMoves} />
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ─────────────────────────────────────────────
// 스켈레톤 - 더 현대적인 디자인
// ─────────────────────────────────────────────
function GameListSkeleton() {
  return (
    <div className="space-y-4">
      {[...Array(6)].map((_, i) => (
        <div key={i} className="pixel-frame bg-chess-surface/90 p-4">
          <div className="flex items-center gap-4">
            <div className="w-10 h-10 rounded-[var(--pixel-radius)] bg-chess-border/30 animate-pulse" />
            <div className="flex-1 space-y-2">
              <div className="h-4 bg-chess-border/20 rounded animate-pulse w-3/4" />
              <div className="h-3 bg-chess-border/15 rounded animate-pulse w-1/2" />
            </div>
            <div className="w-16 h-3 bg-chess-border/20 rounded animate-pulse" />
          </div>
        </div>
      ))}
    </div>
  );
}

// ─────────────────────────────────────────────
// 메인 섹션
// ─────────────────────────────────────────────
interface GameHistorySectionProps {
  username: string;
  platform: Platform;
  timeClass: TimeClass;
  sinceMs?: number;
  untilMs?: number;
  focusGameId?: string | null;
}

export default function GameHistorySection({
  username, platform, timeClass, sinceMs, untilMs, focusGameId,
}: GameHistorySectionProps) {
  const { t } = useTranslation();
  const { status: sessionStatus } = useSession();
  const [maxGames, setMaxGames] = useState(30);
  const gamesListRef = useRef<HTMLDivElement>(null);
  const prevGamesLength = useRef(0);
  const handledFocusGameIdRef = useRef<string | null>(null);

  const { data: persistedAnalyzedGameIds = [] } = useQuery({
    queryKey: ["my-analyzed-game-ids", sessionStatus],
    enabled: sessionStatus === "authenticated",
    queryFn: async () => {
      try {
        const token = await getBackendJwt();
        if (!token) return [] as string[];

        const gameIds = new Set<string>();
        const pageSize = 100;
        const maxPages = 50;

        for (let page = 1; page <= maxPages; page += 1) {
          const result = await getMyAnalyzedGames(token, page, pageSize);
          for (const item of result.items ?? []) {
            if (item.game_id) gameIds.add(item.game_id);
          }
          if (page * pageSize >= (result.total ?? 0)) break;
        }

        return Array.from(gameIds);
      } catch {
        return [] as string[];
      }
    },
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });

  const persistedAnalyzedSet = useMemo(
    () => new Set(persistedAnalyzedGameIds),
    [persistedAnalyzedGameIds],
  );

  const { data: games, isLoading, isError, refetch } = useQuery({
    queryKey: ["games-list", platform, username, timeClass, sinceMs, untilMs, maxGames],
    queryFn: () => getRecentGamesList(platform, username, timeClass, maxGames, sinceMs, untilMs),
    enabled: !!username,
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });

  // 새로운 게임이 로드되면 스크롤을 새 게임 위치로 이동
  useEffect(() => {
    if (games && games.length > prevGamesLength.current && prevGamesLength.current > 0) {
      // 새로 로드된 게임의 첫 번째 요소로 스크롤
      const newGameIndex = prevGamesLength.current;
      const gameElements = gamesListRef.current?.children;
      if (gameElements && gameElements[newGameIndex]) {
        gameElements[newGameIndex].scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }
    prevGamesLength.current = games?.length ?? 0;
  }, [games]);

  useEffect(() => {
    if (!focusGameId || !games || games.length === 0) return;
    if (handledFocusGameIdRef.current === focusGameId) return;

    const found = games.some((g) => g.game_id === focusGameId);
    if (!found) {
      if (games.length >= maxGames && maxGames < 180) {
        const expandTimer = window.setTimeout(() => setMaxGames((prev) => prev + 30), 0);
        return () => window.clearTimeout(expandTimer);
      }
      return;
    }

    handledFocusGameIdRef.current = focusGameId;
    const openAndScroll = () => {
      const event = new CustomEvent("openGameCard", { detail: { gameId: focusGameId } });
      window.dispatchEvent(event);
      const element = document.getElementById(`game-card-${focusGameId}`);
      if (element) {
        element.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    };

    openAndScroll();
    const timer = window.setTimeout(openAndScroll, 120);
    return () => window.clearTimeout(timer);
  }, [focusGameId, games, maxGames]);

  if (!username) {
    return (
      <div className="flex flex-col items-center py-24 gap-3 text-chess-muted">
        <PixelPawnGlyph className="opacity-50" size={52} />
        <p className="text-sm">{t("dh.emptyState")}</p>
      </div>
    );
  }

  if (isLoading) return <GameListSkeleton />;

  if (isError) {
    return (
      <div className="flex flex-col items-center py-16 gap-3 text-chess-muted">
        <PixelWarnGlyph className="text-chess-warn" size={40} />
        <p className="text-sm">{t("gh.error")}</p>
        <button onClick={() => refetch()} className="text-xs text-chess-accent hover:underline">
          {t("gh.retry")}
        </button>
      </div>
    );
  }

  if (!games || games.length === 0) {
    return (
      <div className="flex flex-col items-center py-16 gap-3 text-chess-muted">
        <PixelInboxGlyph size={40} className="opacity-45" />
        <p className="text-sm">{t("gh.noGamesPeriod")}</p>
      </div>
    );
  }

  const wins  = games.filter(g => g.result === "win").length;
  const draws = games.filter(g => g.result === "draw").length;
  const losses = games.filter(g => g.result === "loss").length;

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* 결과 요약 헤더 */}
      <div className="pixel-frame bg-chess-bg/92 dark:bg-chess-elevated/20 p-4 sm:p-5">
        <div className="flex flex-col sm:flex-row items-start justify-between gap-4 sm:gap-5">
          <div>
            <h3 className="text-base sm:text-lg font-bold text-chess-primary mb-2">{t("gh.summary.title")}</h3>
            <div className="flex flex-wrap items-center gap-3 sm:gap-6 text-sm">
              <div className="flex items-center gap-1.5 sm:gap-2">
                <span className="text-chess-muted">{t("gh.summary.total")}</span>
                <span className="text-lg sm:text-xl font-bold text-chess-primary">{games.length}</span>
                <span className="text-chess-muted">{t("gh.summary.game")}</span>
              </div>
              <div className="flex items-center gap-x-3 sm:gap-x-4 gap-y-2 flex-wrap">
                <div className="flex items-center gap-1 min-w-fit">
                  <span className="text-base sm:text-lg font-bold text-chess-win">{wins}</span>
                  <span className="text-xs sm:text-sm text-chess-win/90">{t("gh.summary.win")}</span>
                </div>
                <div className="flex items-center gap-1 min-w-fit">
                  <span className="text-base sm:text-lg font-bold text-amber-900 dark:text-amber-400">{draws}</span>
                  <span className="text-xs sm:text-sm text-amber-800/90 dark:text-amber-400/75">{t("gh.summary.draw")}</span>
                </div>
                <div className="flex items-center gap-1 min-w-fit">
                  <span className="text-base sm:text-lg font-bold text-chess-loss">{losses}</span>
                  <span className="text-xs sm:text-sm text-chess-loss/90">{t("gh.summary.loss")}</span>
                </div>
              </div>
            </div>
          </div>

          {/* 승률 바와 퍼센트 */}
          <div className="text-right w-full sm:w-auto">
            <div className="text-xs sm:text-sm text-chess-muted mb-1.5 sm:mb-2">{t("gh.summary.winRate")}</div>
            <div className="flex items-center gap-3">
              <div className="flex flex-row flex-1 sm:flex-none sm:w-48 h-2.5 overflow-hidden bg-chess-elevated/80 dark:bg-chess-bg/60 border border-chess-border/50">
                {wins > 0  && <div style={{ width: `${wins  / games.length * 100}%` }} className="h-full shrink-0 bg-emerald-700 dark:bg-emerald-600/90 transition-all duration-500" />}
                {draws > 0 && <div style={{ width: `${draws / games.length * 100}%` }} className="h-full shrink-0 bg-amber-700 dark:bg-amber-600/90 transition-all duration-500" />}
                {losses > 0 && <div style={{ width: `${losses / games.length * 100}%` }} className="h-full shrink-0 bg-red-700 dark:bg-red-600/90 transition-all duration-500" />}
              </div>
              <span className="text-lg font-bold text-chess-primary">
                {Math.round((wins / games.length) * 100)}%
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* 게임 목록 */}
      <div ref={gamesListRef} className="space-y-4">
        {games.map((game) => (
          <GameCard
            key={game.game_id}
            game={game}
            username={username}
            timeClass={timeClass}
            isPersistedAnalyzed={persistedAnalyzedSet.has(game.game_id)}
          />
        ))}
      </div>

      {/* 더 보기 */}
      {games.length >= maxGames && (
        <div className="flex justify-center pt-4">
          <button
            type="button"
            onClick={() => setMaxGames((p) => p + 30)}
            className="group font-pixel pixel-btn px-6 py-2.5 text-sm font-medium text-chess-primary bg-chess-surface/85 dark:bg-chess-elevated/25 hover:bg-chess-elevated dark:hover:bg-chess-elevated/40"
          >
            <span className="flex items-center gap-2">
              <span>{t("gh.btn.loadMore")}</span>
              <span className="text-chess-muted">(+30)</span>
              <span className="transition-transform duration-200 group-hover:translate-x-0.5 text-chess-muted" aria-hidden>
                &rarr;
              </span>
            </span>
          </button>
        </div>
      )}
    </div>
  );
}
