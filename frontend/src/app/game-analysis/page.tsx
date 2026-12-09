"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { signIn, useSession } from "next-auth/react";

import { getRecentGamesList } from "@/features/dashboard/api";
import GameAnalysisPanel from "@/features/dashboard/components/GameAnalysisPanel";
import { useAnalysisQueue } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { PixelChartGlyph, PixelHourglassGlyph, PixelTargetGlyph } from "@/shared/components/ui/PixelGlyphs";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform, TimeClass } from "@/shared/types";
import "@/features/dashboard/review-editorial.css";

function ReviewEntry() {
  const { language } = useTranslation();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [timeClass, setTimeClass] = useState<TimeClass>("blitz");
  const en = language === "en";

  return (
    <section className="review-editorial review-entry">
      <header className="review-heading">
        <span className="review-eyebrow">{en ? "THE REVIEW" : "대국 복기"}</span>
        <h1>{en ? "Every game has a story." : "한 판의 이야기를 다시 보다."}</h1>
        <p>{en ? "Find a recent game, then explore its turning points move by move." : "최근 대국을 찾아 한 수씩 돌아보고, 승부를 바꾼 순간을 살펴보세요."}</p>
      </header>
      <div className="review-entry-grid">
        <div>
          <span className="review-eyebrow">01 / {en ? "FIND A GAME" : "대국 찾기"}</span>
          <h2>{en ? "Start with a player." : "플레이어부터 찾아보세요."}</h2>
          <p>{en ? "Search Chess.com records and choose a game from the live history. Sign in to start the engine review." : "Chess.com 전적을 검색하고 최근 대국에서 복기할 게임을 고르세요. 엔진 분석을 시작하려면 로그인이 필요합니다."}</p>
        </div>
        <form className="review-search" onSubmit={(event) => {
          event.preventDefault();
          const name = username.trim();
          if (name) router.push(`/dashboard?${new URLSearchParams({ platform: "chess.com", username: name, timeClass }).toString()}`);
        }}>
          <label htmlFor="review-username">{en ? "Chess.com username" : "Chess.com 사용자 이름"}</label>
          <input id="review-username" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" required placeholder={en ? "Enter a username" : "사용자 이름 입력"} />
          <label htmlFor="review-time-class">{en ? "Time control" : "대국 방식"}</label>
          <select id="review-time-class" value={timeClass} onChange={(event) => setTimeClass(event.target.value as TimeClass)}>
            <option value="bullet">{en ? "Bullet" : "불릿"}</option>
            <option value="blitz">{en ? "Blitz" : "블리츠"}</option>
            <option value="rapid">{en ? "Rapid" : "래피드"}</option>
            <option value="classical">{en ? "Classical" : "클래시컬"}</option>
          </select>
          <button type="submit" disabled={!username.trim()}>{en ? "Find games" : "대국 찾기"} <span aria-hidden="true">→</span></button>
        </form>
      </div>
    </section>
  );
}

function GameAnalysisRoute() {
  const params = useSearchParams();
  return params.get("gameId")?.trim() ? <GameAnalysisPageContent /> : <ReviewEntry />;
}


function GameAnalysisPageContent() {
  const { t, language } = useTranslation();
  const params = useSearchParams();
  const router = useRouter();
  const { status } = useSession();
  const { stockfishDepth } = useSettings();
  const queue = useAnalysisQueue();
  const platform: Platform = params.get("platform") === "lichess" ? "lichess" : "chess.com";
  const username = (params.get("username") ?? "").trim();
  const timeClassParam = params.get("timeClass");
  const timeClass: TimeClass = timeClassParam === "bullet" || timeClassParam === "rapid" || timeClassParam === "classical" ? timeClassParam : "blitz";
  const gameId = (params.get("gameId") ?? "").trim();
  const requestedDepth = Number(params.get("depth"));
  const depth = [12, 18, 24].includes(requestedDepth) ? requestedDepth : stockfishDepth;
  const autoStart = params.get("autostart") === "1";
  const reviewKey = JSON.stringify([platform, gameId, depth]);
  const autoStarted = useRef<string | null>(null);
  const dashboardHref = username
    ? `/dashboard?platform=${encodeURIComponent(platform)}&username=${encodeURIComponent(username)}&timeClass=${encodeURIComponent(timeClass)}`
    : "/dashboard";

  const existingReview = queue.getItem(platform, gameId, depth);
  const { data: games, isLoading, isError, refetch } = useQuery({
    queryKey: ["game-analysis-page", platform, username, timeClass, gameId],
    queryFn: async () => {
      for (let maxGames = 50; ; maxGames = Math.min(180, maxGames + 30)) {
        const recent = await getRecentGamesList(platform, username, timeClass, maxGames);
        if (recent.some((game) => game.game_id === gameId) || recent.length < maxGames || maxGames === 180) return recent;
      }
    },
    enabled: Boolean(username && gameId && !existingReview),
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
  const targetGame = games?.find((game) => game.game_id === gameId);
  const queueItem = queue.getItem(platform, gameId, depth, targetGame?.pgn);
  const result = queueItem?.result;
  const sourcePgn = targetGame?.pgn || queueItem?.pgn;
  const isSignedIn = status === "authenticated";
  const isAnalyzing = queueItem?.status === "queued" || queueItem?.status === "analyzing";
  const isAnalysisError = queueItem?.status === "error";

  const date = targetGame?.played_at ? new Date(targetGame.played_at).toLocaleDateString(language === "en" ? "en-US" : "ko-KR") : "";
  const queueLabel = queueItem?.label ?? (targetGame ? `${date ? `${date} · ` : ""}${targetGame.white} vs ${targetGame.black}` : gameId);

  useEffect(() => {
    if (!autoStart || !isSignedIn || !targetGame?.pgn || autoStarted.current === reviewKey) return;
    autoStarted.current = reviewKey;
    if (queueItem && queueItem.status !== "error") return;
    queue.enqueue(platform, gameId, targetGame.pgn, depth, queueLabel, dashboardHref);
  }, [autoStart, dashboardHref, depth, gameId, isSignedIn, platform, queue, queueItem, queueLabel, reviewKey, targetGame?.pgn]);

  const startAnalysis = () => {
    if (!isSignedIn) { void signIn(); return; }
    if (sourcePgn) queue.enqueue(platform, gameId, sourcePgn, depth, queueLabel, dashboardHref);
  };
  const close = () => {
    if (window.opener) window.close();
    else router.push(dashboardHref);
  };
  const notFound = gameId && username && !queueItem && !isLoading && !isError && !targetGame;
  const analysisData = result && {
    ...result,
    opening: {
      ...result.opening,
      name: result.opening?.name ?? targetGame?.opening_name ?? undefined,
      eco: result.opening?.eco ?? targetGame?.opening_eco ?? undefined,
    },
  };
  const whitePlayer = targetGame?.white ?? analysisData?.white_player;
  const orientation = whitePlayer?.toLowerCase() === username.toLowerCase() ? "white" : "black";

  return (
    <section className="review-editorial review-detail mx-auto w-full max-w-6xl space-y-4 sm:space-y-6">
      {!analysisData && <header className="review-heading">
        <span className="review-eyebrow">{language === "en" ? "THE REVIEW" : "대국 복기"}</span>
        <h1>{queueLabel || (language === "en" ? "Game review" : "대국 복기")}</h1>
        <Link href={dashboardHref} className="review-back">{language === "en" ? "← Back to records" : "← 전적으로 돌아가기"}</Link>
      </header>}
      {gameId && !username && <div className="pixel-frame p-4 text-sm text-chess-loss">{t("ga.page.missingSearchContext")}</div>}
      {gameId && username && isLoading && !queueItem && <div className="pixel-frame p-4 text-sm text-chess-muted">{t("ga.page.loadingGame")}</div>}
      {gameId && username && isError && !queueItem && (
        <div className="pixel-frame p-4 space-y-2 text-chess-loss">
          <p>{t("gh.error")}</p>
          <button type="button" onClick={() => refetch()} className="pixel-btn px-3 py-1.5">{t("gh.retry")}</button>
        </div>
      )}
      {(targetGame || queueItem) && (!analysisData || isAnalysisError) && !isAnalyzing && (
        <div className="pixel-frame bg-chess-surface/50 p-4 flex flex-wrap items-center gap-3">
          <button type="button" onClick={startAnalysis} disabled={!sourcePgn || status === "loading"}
            className="font-pixel pixel-btn inline-flex items-center gap-2 px-4 py-2.5 bg-chess-accent/20 text-chess-accent border-chess-accent/55 disabled:opacity-50">
            {isSignedIn ? <PixelChartGlyph size={16} /> : <PixelTargetGlyph size={16} />}
            {isAnalysisError ? t("gh.retry") : isSignedIn ? t("review.freeStart") : t("gh.btn.signInToAnalyze")}
          </button>
          <span className="text-xs text-chess-muted">{t("ga.page.depthLabel").replace("{depth}", String(depth))}</span>
          {!sourcePgn && <p className="text-xs text-chess-loss">{t("ga.page.pgnMissing")}</p>}
          {!isSignedIn && <p className="text-xs text-chess-muted">{t("gh.analyze.loginRequired")}</p>}
        </div>
      )}
      {notFound && !analysisData && (
        <div className="pixel-frame p-4 space-y-3">
          <p className="text-sm text-chess-muted">{t("ga.page.gameNotFound")}</p>
          <Link href={dashboardHref} className="font-pixel pixel-btn inline-flex px-3 py-2 text-xs">{t("ga.page.backToDashboard")}</Link>
        </div>
      )}
      {isAnalyzing && queueItem && (
        <div className="pixel-frame p-4 bg-chess-surface/65" role="status">
          <p className="flex items-center gap-2 text-sm font-semibold text-chess-primary">
            <PixelHourglassGlyph size={16} />
            {queueItem.phase === "preview" ? t("review.previewProgress") : queueItem.phase === "refining" ? t("review.refineProgress") : t("gh.analyze.queued")}
          </p>
          {queueItem.phase && queueItem.totalMoves > 0 && (
            <>
              <progress className="mt-3 h-2.5 w-full accent-chess-accent" value={queueItem.progress} max={queueItem.totalMoves} />
              <p className="mt-1 text-xs text-chess-muted tabular-nums">{t("gh.analyze.streaming").replace("{current}", String(queueItem.progress)).replace("{total}", String(queueItem.totalMoves))}</p>
            </>
          )}
        </div>
      )}
      {isAnalysisError && <div role="alert" className="pixel-frame p-4 text-sm text-chess-loss">{queueItem?.error || t("gh.analyze.error")}</div>}
      {analysisData && <GameAnalysisPanel key={reviewKey} data={analysisData} onClose={close} boardOrientation={orientation} />}
    </section>
  );
}

export default function GameAnalysisPage() {
  return <Suspense fallback={<div className="pixel-frame p-4 text-sm text-chess-muted">Loading...</div>}><GameAnalysisRoute /></Suspense>;
}
