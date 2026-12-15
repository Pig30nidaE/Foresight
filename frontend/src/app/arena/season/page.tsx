"use client";

import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { useArenaConfig, useSeason, useSeasons } from "@/features/arena/data/queries";
import { ArenaLink, useArenaHref } from "../ArenaShell";
import SeasonSetup from "./SeasonSetup";
import SeasonDashboard from "./SeasonDashboard";
import styles from "./season.module.css";

function SeasonPage() {
  const href = useArenaHref();
  const router = useRouter();
  const search = useSearchParams();
  const history = useSeasons();
  const records = history.data?.pages.flatMap(page => page.seasons) ?? [];
  const creating = search.has("new");
  const id = creating ? "" : search.get("id") || records[0]?.id || "";
  const current = useSeason(id);
  const config = useArenaConfig();
  const setup = creating || (!id && history.isSuccess);
  return <div className={styles.page}>
    <header className={styles.toolbar}>
      <h1>시즌 <span>프로토타입</span></h1>
      <div className={styles.actions}>
        {!!records.length && <select aria-label="시즌 기록" value={id} onChange={e => router.push(href(`/season?id=${e.target.value}`))}>
          {!id && <option value="" disabled>이전 시즌 보기</option>}
          {id && !records.some(row => row.id === id) && <option value={id}>{current.data?.name ?? "선택한 시즌"}</option>}
          {records.map(row => <option key={row.id} value={row.id}>{row.name} · {new Date(row.created_at).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" })}</option>)}
        </select>}
        {history.hasNextPage && <button type="button" disabled={history.isFetchingNextPage} onClick={() => history.fetchNextPage()}>기록 더 보기</button>}
        {!setup && config.data?.start_allowed && <ArenaLink className={styles.primary} href={href("/season?new=1")}><Plus size={16} />새 시즌</ArenaLink>}
      </div>
    </header>
    {history.isError && <p role="alert">시즌 목록을 불러오지 못했습니다. <button onClick={() => history.refetch()}>다시 시도</button></p>}
    {id && current.isError && <p role="alert">시즌을 불러오지 못했습니다. 주소와 서버 연결을 확인하세요. <button onClick={() => current.refetch()}>다시 시도</button></p>}
    {config.isError && <p role="alert">모델 설정을 불러오지 못했습니다. <button onClick={() => config.refetch()}>다시 시도</button></p>}
    {(setup ? config.isLoading : id ? current.isLoading : history.isLoading) && <p role="status">시즌을 불러오는 중입니다.</p>}
    {setup && config.data && <SeasonSetup config={config.data} refresh={() => config.refetch()} refreshing={config.isFetching} />}
    {current.data && <SeasonDashboard key={current.data.id} season={current.data} canControl={!!config.data?.start_allowed} />}
  </div>;
}

export default function Page() {
  return <Suspense fallback={<p>시즌을 불러오는 중입니다.</p>}><SeasonPage /></Suspense>;
}
