"use client";

import { useQueries } from "@tanstack/react-query";
import { useState } from "react";
import { useProviderCooldown } from "../usePlayerRecords";
import {
  getFirstMoveStats,
  getOpeningTree,
  getBestWorstOpenings,
  getTimePressure,
} from "@/features/dashboard/api";
import type { Platform } from "@/shared/types";
import type { TimeFilter } from "../records";

import FirstMoveBar from "./charts/FirstMoveBar";
import OpeningTreeTable from "./charts/OpeningTreeTable";
import BestWorstCard from "./charts/BestWorstCard";
import BlunderTimeline from "./charts/BlunderTimeline";
import SectionHeader from "@/shared/components/ui/SectionHeader";
import {
  FirstMovesSkeleton,
  OpeningTreeSkeleton,
  BestWorstSkeleton,
  TimelineSkeleton,
} from "@/shared/components/ui/SkeletonCard";
import { useTranslation } from "@/shared/lib/i18n";
import { TriangleAlert } from "lucide-react";
import Image from "next/image";

const GAME_COUNT_PRESETS = [50, 100, 200, 300, 500] as const;

interface AnalysisSectionProps {
  username: string;
  platform: Platform;
  timeClass: TimeFilter;
  sinceMs?: number;
  untilMs?: number;
}

export default function AnalysisSection({
  username,
  platform,
  timeClass,
  sinceMs,
  untilMs,
}: AnalysisSectionProps) {
  const [treeViewSide, setTreeViewSide] = useState<"white" | "black">("white");
  const [maxGames, setMaxGames] = useState<number>(100);
  const [pendingMaxGames, setPendingMaxGames] = useState<number>(100);
  const { t } = useTranslation();
  const args = [platform, username, timeClass, sinceMs, untilMs] as const;
  const key = ["statistics", ...args, maxGames];
  const options = { staleTime: 300_000, gcTime: 1_800_000, refetchOnWindowFocus: false, retry: false };
  const queries = useQueries({
    queries: [
      { ...options, queryKey: [...key, "first-moves"], queryFn: () => getFirstMoveStats(...args, maxGames) },
      { ...options, queryKey: [...key, "tree-white"], queryFn: () => getOpeningTree(...args, "white", maxGames) },
      { ...options, queryKey: [...key, "tree-black"], queryFn: () => getOpeningTree(...args, "black", maxGames) },
      { ...options, queryKey: [...key, "best-worst"], queryFn: () => getBestWorstOpenings(...args, maxGames) },
      { ...options, queryKey: [...key, "pressure"], queryFn: () => getTimePressure(...args, maxGames) },
    ],
  });
  const failed = queries.filter((query) => query.isError);
  const cooldown = useProviderCooldown(failed[0]?.error, failed[0]?.errorUpdatedAt ?? 0);
  const [
    { data: firstMoves, isLoading: loadingFirst, isSuccess: firstMovesLoaded },
    { data: openingTreeWhite, isLoading: loadingTreeW, isSuccess: treeWLoaded },
    { data: openingTreeBlack, isLoading: loadingTreeB, isSuccess: treeBLoaded },
    { data: bestWorst, isLoading: loadingBW, isSuccess: bwLoaded },
    { data: timePressure, isLoading: loadingTP, isSuccess: timePressureLoaded },
  ] = queries;
  const totalGames = firstMoves?.total_games ?? 0;
  const insufficientData = firstMovesLoaded && username !== "" && totalGames < 5;

  const section1Progress = loadingFirst ? 0 : firstMovesLoaded ? 100 : 0;
  const section2LoadedCount = Number(treeWLoaded) + Number(treeBLoaded) + Number(bwLoaded);
  const section2Progress = Math.round((section2LoadedCount / 3) * 100);
  const section3Progress = loadingTP ? 0 : timePressureLoaded ? 100 : 0;

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* 게임 횟수 선택 UI */}
      <div className="pixel-frame pixel-hud-fill flex flex-wrap items-center gap-x-2 gap-y-2 px-3 py-2 min-w-0">
        <span className="text-xs font-medium text-chess-primary/75 dark:text-chess-muted shrink-0">{t("as.gameCount")}</span>
        <div className="min-w-0 max-w-full overflow-x-auto overscroll-x-contain [scrollbar-width:thin]">
        <div className="inline-flex overflow-hidden border-2 border-chess-border">
          {GAME_COUNT_PRESETS.map((size) => (
            <button
              key={size}
              type="button"
              onClick={() => setPendingMaxGames(size)}
              className={`font-pixel px-2 sm:px-2.5 py-1 text-xs font-medium ${
                pendingMaxGames === size
                  ? "bg-chess-accent text-white dark:bg-chess-accent/30 dark:text-chess-accent"
                  : "bg-chess-bg dark:bg-chess-bg/50 text-chess-muted hover:text-chess-primary"
              }`}
            >
              <span className="sm:hidden">{size}</span>
              <span className="hidden sm:inline">{size} {t("as.games")}</span>
            </button>
          ))}
        </div>
        </div>
        <button
          type="button"
          onClick={() => setMaxGames(pendingMaxGames)}
          disabled={pendingMaxGames === maxGames}
          className={`font-pixel pixel-btn px-2.5 py-1 text-xs font-semibold shrink-0 ${
            pendingMaxGames === maxGames
              ? "bg-chess-border/60 text-chess-muted cursor-not-allowed opacity-70"
              : "bg-chess-inverse text-white"
          }`}
        >
          {t("as.apply")}
        </button>
        <span className="hidden sm:inline text-xs text-chess-primary/70 dark:text-chess-muted">
          {t("as.currentInfo").replace("{n}", String(maxGames))}
        </span>
      </div>

      {failed.length > 0 && <p role="alert" className="flex flex-wrap items-center gap-3 text-sm text-chess-muted">
        {cooldown ?? t("gh.error")}
        <button type="button" disabled={!!cooldown} className="text-chess-accent underline"
          onClick={() => failed.forEach((query) => void query.refetch())}>{t("gh.retry")}</button>
      </p>}

      {/* 5게임 미만 블러 오버레이 */}
      {insufficientData && (
        <div className="pixel-frame flex items-center gap-3 bg-amber-700/12 dark:bg-amber-500/15 border-amber-800/50 dark:border-amber-400/40 px-5 py-4">
          <TriangleAlert className="shrink-0 text-chess-warn" size={24} aria-hidden />
          <div>
            <p className="font-semibold text-amber-800 dark:text-amber-200 text-sm">{t("as.insufficient")}</p>
            <p className="text-amber-800/80 dark:text-amber-200/75 text-xs mt-0.5">
              {t("as.insufficientDesc")
                .replace("{tc}", timeClass.toUpperCase())
                .replace("{n}", String(totalGames))}
            </p>
          </div>
        </div>
      )}

      {/* ── Section 1 ── */}
      <section
        className={`pixel-frame pixel-hud-fill p-4 sm:p-8 relative ${insufficientData ? "opacity-40 pointer-events-none select-none" : ""}`}
      >
        {insufficientData && <div className="absolute inset-0 z-10 pixel-lock-overlay" aria-hidden />}
        <SectionHeader
          title={t("as.section1Title")}
          desc={t("as.section1Desc")}
          isLoading={loadingFirst}
          progressPercent={section1Progress}
        />
        {loadingFirst ? (
          <FirstMovesSkeleton />
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-10">
            <FirstMoveBar data={firstMoves?.white ?? []} side="white" />
            <FirstMoveBar data={firstMoves?.black ?? []} side="black" />
          </div>
        )}
      </section>

      {/* ── Section 2 ── */}
      <section className={`grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 ${insufficientData ? "opacity-40 pointer-events-none select-none" : ""}`}>
        <div className="lg:col-span-2 pixel-frame pixel-hud-fill p-4 sm:p-8 relative">
          {insufficientData && <div className="absolute inset-0 z-10 pixel-lock-overlay" aria-hidden />}
          <SectionHeader
            title={t("as.section2Title")}
            desc={t("as.section2Desc")}
            isLoading={loadingTreeW || loadingTreeB || loadingBW}
            progressPercent={section2Progress}
          />
          {/* 백/흑 탭 */}
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1">
              {(["white", "black"] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setTreeViewSide(s)}
                  className={`font-pixel pixel-btn px-3 py-1 text-xs font-medium ${
                    treeViewSide === s
                      ? s === "white"
                        ? "bg-chess-bg dark:bg-chess-elevated text-chess-primary"
                        : "bg-chess-inverse text-white"
                      : "bg-chess-border/40 dark:bg-chess-bg/40 text-chess-muted hover:text-chess-primary"
                  }`}
                >
                  <span className="inline-flex items-center gap-1.5">
                    {s === "white" ? (
                      <Image src="/chess/pieces/wK.svg" alt="" width={18} height={18} />
                    ) : (
                      <Image src="/chess/pieces/bK.svg" alt="" width={18} height={18} />
                    )}
                    {s === "white" ? t("as.white") : t("as.black")}
                  </span>
                </button>
              ))}
            </div>
          </div>
          {loadingTreeW || loadingTreeB ? (
            <OpeningTreeSkeleton />
          ) : (
            <OpeningTreeTable
              data={treeViewSide === "white" ? (openingTreeWhite ?? []) : (openingTreeBlack ?? [])}
              side={treeViewSide}
            />
          )}
        </div>
        <div className="pixel-frame pixel-hud-fill p-4 sm:p-8 relative">
          {insufficientData && <div className="absolute inset-0 z-10 pixel-lock-overlay" aria-hidden />}
          <SectionHeader
            title={t("as.section2b.title")}
            desc={t("as.section2b.desc")}
            isLoading={loadingBW}
            progressPercent={section2Progress}
          />
          {loadingBW ? (
            <BestWorstSkeleton />
          ) : bestWorst ? (
            <BestWorstCard data={bestWorst} />
          ) : (
            <p className="text-chess-muted text-sm">{t("as.noData")}</p>
          )}
        </div>
      </section>

      {/* ── Section 3 – 시간 압박 ── */}
      <section
        className={`pixel-frame pixel-hud-fill p-4 sm:p-8 relative ${insufficientData ? "opacity-40 pointer-events-none select-none" : ""}`}
      >
        {insufficientData && <div className="absolute inset-0 z-10 pixel-lock-overlay" aria-hidden />}
        <SectionHeader
          title={t("as.section3Title")}
          desc={t("as.section3Desc")}
          isLoading={loadingTP}
          progressPercent={section3Progress}
        />
        {loadingTP ? <TimelineSkeleton /> : <BlunderTimeline data={timePressure} />}
      </section>
    </div>
  );
}
