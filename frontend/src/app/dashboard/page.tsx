"use client";

import { Suspense, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import axios from "axios";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { parsePlayedAt } from "@/shared/lib/gameAnalysisHref";
import type { Platform } from "@/shared/types";
import GameHistorySection from "@/features/dashboard/components/GameHistorySection";
import RecordHeader from "@/features/dashboard/components/RecordHeader";
import RecordStatistics from "@/features/dashboard/components/RecordStatistics";
import PlayerSearch from "@/features/dashboard/PlayerSearch";
import { isTimeClass, summary, type TimeFilter } from "@/features/dashboard/records";
import { usePlayerRecords, useProviderCooldown } from "@/features/dashboard/usePlayerRecords";
import styles from "@/features/dashboard/records.module.css";

const AnalysisSection = dynamic(() => import("@/features/dashboard/components/AnalysisSection"));

interface PlayerProps {
  username: string;
  platform: Platform;
  control: TimeFilter;
  focusId: string | null;
  playedAt?: number;
}

function Ledger({ username, platform, control, focusId, playedAt }: PlayerProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const { profile, history, rows, focusIndex, finding, pinned, target, refresh } = usePlayerRecords(platform, username, control, focusId, playedAt);
  const [details, setDetails] = useState(false);
  const stats = useMemo(() => summary(rows), [rows]);
  const busy = profile.isPending || profile.isFetching || history.isFetching || !!target?.isFetching;
  const failed = profile.error ? profile : history.error ? history : target;
  const error = failed?.error;
  const status = axios.isAxiosError(error) ? error.response?.status : null;
  const cooldown = useProviderCooldown([profile, history, target]);
  const message = status === 404 ? t("dh.userNotFound") : cooldown ?? t("gh.error");
  return <div className={styles.records}>
    <RecordHeader platform={platform} username={username} profile={profile.data} control={control}
      busy={busy} limited={!!cooldown} updatedAt={error ? 0 : history.dataUpdatedAt} refresh={refresh} />
    {error && <div className={styles.notice} role="alert">
      {message}
      {status !== 404 && <button disabled={busy || !!cooldown} onClick={() => target?.error ? void target.refetch() : history.isFetchNextPageError ? void history.fetchNextPage() : void refresh()}>
        {t("gh.retry")}
      </button>}
    </div>}
    {!error && (!history.data || finding) && <p className={styles.notice} role="status">{t("dh.loading")}</p>}
    {focusId && focusIndex < 0 && !pinned && history.data && !finding && !error && <p className={styles.notice} role="status">{t("ga.page.gameNotFound")}</p>}
    {profile.data && history.data && !finding && <>
      <div className={styles.ledger}>
        <RecordStatistics profile={profile.data} control={control} rows={rows} stats={stats} updatedAt={history.dataUpdatedAt} />
        <GameHistorySection key={focusIndex >= 0 ? focusId : null} pinned={pinned} profile={profile.data} control={control} rows={rows} stats={stats}
          focusIndex={focusIndex} hasMore={history.hasNextPage && !cooldown} loadingMore={busy}
          loadMore={async () => (await history.fetchNextPage()).isSuccess} />
      </div>
      {!!rows.length && <div className={styles.analysis}>
        <button type="button" aria-expanded={details} onClick={() => setDetails(!details)}>
          {en ? "Detailed statistics" : "상세 통계 분석"}<ChevronDown size={16} />
        </button>
        {details && <AnalysisSection username={profile.data.username} platform={platform} timeClass={control} />}
      </div>}
    </>}
  </div>;
}

function DashboardContent() {
  const params = useSearchParams();
  const { language } = useTranslation();
  const username = params.get("username")?.trim();
  const platform = params.get("platform") === "lichess" ? "lichess" : "chess.com";
  const time = params.get("timeClass");
  const control = isTimeClass(time) ? time : "all";
  if (!username) return <section className={styles.search}>
    <h1>{language === "en" ? "Player records" : "플레이어 전적"}</h1>
    <PlayerSearch showTimeClass showBookmarks />
  </section>;
  return <Ledger key={`${platform}/${username}/${control}`} username={username} platform={platform} control={control}
    focusId={params.get("focusGameId")} playedAt={parsePlayedAt(params.get("playedAt"))} />;
}

export default function DashboardPage() {
  return <Suspense><DashboardContent /></Suspense>;
}
