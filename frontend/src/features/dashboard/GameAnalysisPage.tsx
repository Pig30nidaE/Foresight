"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { signIn, useSession } from "next-auth/react";

import { gameLookup } from "./api";
import { parsePlayedAt } from "@/shared/lib/gameAnalysisHref";
import GameAnalysisPanel from "@/features/dashboard/components/GameAnalysisPanel";
import { useAnalysisQueue } from "./contexts/AnalysisQueueContext";
import { dashboardHref as recordsHref } from "./records";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { getMyAnalyzedGame } from "@/features/user-profile/api";
import type { SavedAnalyzedGameDetail } from "@/features/user-profile/types";
import PlayerSearch from "@/features/dashboard/PlayerSearch";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { ChartNoAxesCombined, Hourglass, LogIn } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform, TimeClass } from "@/shared/types";

function ReviewEntry() {
  const { language } = useSettings();
  return <section className="mx-auto flex min-h-[65svh] flex-col items-center justify-center gap-8">
    <h1 className="text-3xl font-bold">{language === "ko" ? "게임 분석" : "Game review"}</h1>
    <PlayerSearch showTimeClass showBookmarks />
  </section>;
}

function GameAnalysisRoute() {
  const params = useSearchParams();
  const saved = params.get("saved")?.trim();
  if (saved) return <SavedReview id={saved} />;
  return params.get("gameId")?.trim() ? <GameAnalysisPageContent /> : <ReviewEntry />;
}

function SavedReview({ id }: { id: string }) {
  const { status, data: session } = useSession();
  const { t } = useTranslation();
  const { data, isError, refetch } = useQuery({
    queryKey: ["saved-game", sessionUserKey(session), id],
    enabled: status === "authenticated",
    gcTime: 0,
    queryFn: async ({ signal }) => {
      const token = await getBackendJwt();
      if (!token) throw new Error(t("gh.analyze.loginRequired"));
      return getMyAnalyzedGame(token, id, signal);
    },
  });
  if (status === "unauthenticated") return <button className="my-10 rounded border border-chess-border px-4 py-2" onClick={() => void signIn()}>{t("gh.btn.signInToAnalyze")}</button>;
  if (isError) return <div role="alert" className="my-8 flex items-center gap-4">{t("ga.page.gameNotFound")}<button className="underline" onClick={() => void refetch()}>{t("gh.retry")}</button></div>;
  if (!data) return <p className="my-8" role="status">{t("ga.page.loadingGame")}</p>;
  if (!data.pgn || !data.platform) return <p className="my-8">{t("ga.page.pgnMissing")}</p>;
  return <GameAnalysisPageContent saved={data} />;
}

function GameAnalysisPageContent({ saved }: { saved?: SavedAnalyzedGameDetail }) {
  const { t, language } = useTranslation();
  const params = useSearchParams();
  const router = useRouter();
  const { status } = useSession();
  const { stockfishDepth } = useSettings();
  const queue = useAnalysisQueue();
  const search = saved ? new URLSearchParams(saved.dashboard_href?.split("?")[1]) : params;
  const platform: Platform = saved?.platform ?? (search.get("platform") === "lichess" ? "lichess" : "chess.com");
  const username = (search.get("username") ?? "").trim();
  const timeClassParam = search.get("timeClass");
  const timeClass: TimeClass = timeClassParam === "bullet" || timeClassParam === "rapid" || timeClassParam === "classical" ? timeClassParam : "blitz";
  const gameId = saved?.game_id ?? (params.get("gameId") ?? "").trim();
  const requestedDepth = saved?.depth ?? Number(params.get("depth"));
  const depth = [12, 18, 24].includes(requestedDepth) ? requestedDepth : stockfishDepth;
  const autoStart = !!saved || params.get("autostart") === "1";
  const reviewKey = JSON.stringify([platform, gameId, depth, saved?.id]);
  const autoStarted = useRef<string | null>(null);
  const playedAt = parsePlayedAt(search.get("playedAt"));
  const dashboardHref = username ? recordsHref(platform, username, timeClass, gameId, playedAt) : "/dashboard";

  const returnHref = saved ? "/mypage?tab=games" : dashboardHref;
  const existingReview = queue.getItem(platform, gameId, depth, saved?.pgn);
  const needsGame = Boolean(!saved && username && gameId && !existingReview);
  const { data: recentGame, isPending, isError, refetch } = useQuery({
    ...gameLookup(platform, username, timeClass, gameId, playedAt),
    retry: false,
    enabled: needsGame && status !== "loading",
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
  const targetGame = saved ? undefined : recentGame;
  const inputPgn = saved?.pgn ?? targetGame?.pgn;
  const queueItem = queue.getItem(platform, gameId, depth, inputPgn);
  const result = queueItem?.result;
  const sourcePgn = inputPgn || queueItem?.pgn;
  const proof = saved?.review_proof ?? targetGame?.review_proof ?? queueItem?.reviewProof;
  const isSignedIn = status === "authenticated";
  const isAnalyzing = queueItem?.status === "queued" || queueItem?.status === "analyzing";
  const isAnalysisError = queueItem?.status === "error";

  const date = targetGame?.played_at ? new Date(targetGame.played_at).toLocaleDateString(language === "en" ? "en-US" : "ko-KR") : "";
  const queueLabel = saved?.label ?? queueItem?.label ?? (targetGame ? `${date ? `${date} · ` : ""}${targetGame.white} vs ${targetGame.black}` : gameId);

  useEffect(() => {
    if (!autoStart || !isSignedIn || (!inputPgn && !queueItem) || autoStarted.current === reviewKey) return;
    autoStarted.current = reviewKey;
    // A queued or cached review already fulfilled this intent. Don't recreate it
    // if another tab deletes it or the user returns through browser history.
    if (!saved) {
      const url = new URL(window.location.href);
      url.searchParams.delete("autostart");
      window.history.replaceState(null, "", url);
    }
    if (!inputPgn || (queueItem && queueItem.status !== "error")) return;
    queue.enqueue(platform, gameId, inputPgn, depth, queueLabel, dashboardHref, proof, saved?.id);
  }, [autoStart, dashboardHref, depth, gameId, isSignedIn, platform, queue, queueItem, queueLabel, reviewKey, inputPgn, proof, saved]);

  const startAnalysis = () => {
    if (!isSignedIn) { void signIn(); return; }
    if (sourcePgn) queue.enqueue(platform, gameId, sourcePgn, depth, queueLabel, dashboardHref, proof, saved?.id);
  };
  const close = () => {
    if (window.opener) window.close();
    else router.push(returnHref);
  };
  const notFound = needsGame && !isPending && !isError && !targetGame;
  const analysisData = result && {
    ...result,
    opening: {
      ...result.opening,
      name: result.opening?.name ?? saved?.opening ?? targetGame?.opening_name ?? undefined,
      eco: result.opening?.eco ?? targetGame?.opening_eco ?? undefined,
    },
  };
  const whitePlayer = targetGame?.white ?? analysisData?.white_player;
  const orientation = saved?.color ?? (!username || whitePlayer?.toLowerCase() === username.toLowerCase() ? "white" : "black");

  return (
    <section className={analysisData ? "w-full" : "my-8 space-y-5"}>
      {!analysisData && <header className="flex flex-wrap items-center justify-between gap-4 border-b pb-5">
        <h1 className="text-2xl font-bold">{queueLabel}</h1>
        <Link href={returnHref} className="text-sm text-chess-muted">{language === "en" ? "← Back to records" : "← 전적으로 돌아가기"}</Link>
      </header>}
      {!saved && !username && !queueItem && <div role="alert" className="text-sm text-chess-loss">{t("ga.page.missingSearchContext")}</div>}
      {needsGame && isPending && <p role="status" className="text-sm text-chess-muted">{t("ga.page.loadingGame")}</p>}
      {!saved && username && isError && !queueItem && (
        <div role="alert" className="flex gap-3 text-chess-loss">
          <p>{t("gh.error")}</p>
          <button type="button" onClick={() => void refetch()} className="underline">{t("gh.retry")}</button>
        </div>
      )}
      {(targetGame || saved || queueItem) && (!analysisData || isAnalysisError) && !isAnalyzing && (
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={startAnalysis} disabled={!sourcePgn || status === "loading"}
            className="inline-flex items-center gap-2 rounded bg-chess-accent px-4 py-2.5 font-medium text-chess-bg disabled:opacity-50">
            {isSignedIn ? <ChartNoAxesCombined size={16} /> : <LogIn size={16} />}
            {isAnalysisError ? t("gh.retry") : isSignedIn ? t("review.freeStart") : t("gh.btn.signInToAnalyze")}
          </button>
          <span className="text-xs text-chess-muted">{t("ga.page.depthLabel").replace("{depth}", String(depth))}</span>
          {!sourcePgn && <p className="text-xs text-chess-loss">{t("ga.page.pgnMissing")}</p>}
          {!isSignedIn && <p className="text-xs text-chess-muted">{t("gh.analyze.loginRequired")}</p>}
        </div>
      )}
      {notFound && !analysisData && (
        <p role="alert" className="text-sm text-chess-muted">{t("ga.page.gameNotFound")}</p>
      )}
      {isAnalyzing && queueItem && (
        <div className="py-4" role="status">
          <p className="flex items-center gap-2 text-sm font-semibold text-chess-primary">
            <Hourglass size={16} />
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
      {isAnalysisError && <p role="alert" className="py-4 text-sm text-chess-loss">{queueItem.error || t("gh.analyze.error")}</p>}
      {analysisData && <GameAnalysisPanel key={reviewKey} data={analysisData} onClose={close} boardOrientation={orientation}
        pgn={sourcePgn} platform={platform} timeClass={timeClass} />}
    </section>
  );
}

export default function GameAnalysisPage() {
  return <Suspense fallback={<div className="my-8 text-sm text-chess-muted" role="status">Loading…</div>}><GameAnalysisRoute /></Suspense>;
}
