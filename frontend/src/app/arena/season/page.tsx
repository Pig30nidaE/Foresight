"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { SlidersHorizontal } from "lucide-react";
import { useArenaConfig, useSeason, useSeasons } from "@/features/arena/data/queries";
import { useArenaHref } from "../ArenaShell";
import SeasonSetup from "./SeasonSetup";
import SeasonDashboard from "./SeasonDashboard";
import styles from "./season.module.css";

function SeasonPage() {
  const href = useArenaHref();
  const router = useRouter();
  const search = useSearchParams();
  const history = useSeasons();
  const records = history.data?.pages.flatMap(page => page.seasons) ?? [];
  const config = useArenaConfig();
  const selected = search.get("id");
  const pending = records.find(record => record.running || record.queued);
  const id = selected || pending?.id || (config.data?.start_allowed === false ? records[0]?.id : "") || "";
  const current = useSeason(id);
  const [expanded, setExpanded] = useState<string | null>(null);
  const setup = !id || expanded === id;
  return <div className={styles.page}>
    <header className={styles.toolbar}>
      <h1>시즌 <span>프로토타입</span></h1>
      <div className={styles.actions}>
        {!!records.length && <select aria-label="시즌 기록" value={id} onChange={e => {
          setExpanded(null);
          router.push(href(e.target.value ? `/season?id=${e.target.value}` : "/season"));
        }}>
          {config.data?.start_allowed && !pending && <option value="">{id ? "시즌 설정으로 돌아가기" : "시즌 기록 보기"}</option>}
          {id && !records.some(row => row.id === id) && <option value={id}>{current.data?.name ?? "선택한 시즌"}</option>}
          {records.map(row => <option key={row.id} value={row.id}>{row.name} · {new Date(row.created_at).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" })}</option>)}
        </select>}
        {history.hasNextPage && <button type="button" disabled={history.isFetchingNextPage} onClick={() => history.fetchNextPage()}>기록 더 보기</button>}
        {id && config.data?.start_allowed && <button type="button" className={styles.primary}
          aria-expanded={setup} aria-controls="season-settings" onClick={() => setExpanded(setup ? null : id)}>
          <SlidersHorizontal size={16} />{setup ? "설정 접기" : "시즌 설정"}
        </button>}
      </div>
    </header>
    {history.isError && <p role="alert">시즌 목록을 불러오지 못했습니다. <button onClick={() => history.refetch()}>다시 시도</button></p>}
    {id && current.isError && <p role="alert">시즌을 불러오지 못했습니다. 주소와 서버 연결을 확인하세요. <button onClick={() => current.refetch()}>다시 시도</button></p>}
    {config.isError && <p role="alert">모델 설정을 불러오지 못했습니다. <button onClick={() => config.refetch()}>다시 시도</button></p>}
    {(history.isLoading || config.isLoading || current.isLoading) && <p role="status">시즌을 불러오는 중입니다.</p>}
    {history.isSuccess && config.data && (!id || config.data.start_allowed) && <div id="season-settings" hidden={!setup} className={styles.setup}>
      <SeasonSetup key={id} config={config.data} refresh={() => config.refetch()} refreshing={config.isFetching} />
    </div>}
    {current.data && <SeasonDashboard key={current.data.id} season={current.data} canControl={!!config.data?.start_allowed} />}
  </div>;
}

export default function Page() {
  return <Suspense fallback={<p>시즌을 불러오는 중입니다.</p>}><SeasonPage /></Suspense>;
}
