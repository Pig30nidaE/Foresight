"use client";

import { useState } from "react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { useArenaMatches } from "@/features/arena/data/queries";
import { modelRecords } from "@/features/arena/data/selectors";
import ArenaElo from "../ArenaElo";
import styles from "../catalog.module.css";

type Tab = "elo" | "stats" | "league";

export default function LeaderboardPage() {
  const [tab, setTab] = useState<Tab>("elo");
  return <div className={styles.page}>
    <div><p className={styles.kicker}>FORESIGHT ARENA</p><h1>리더보드</h1></div>
    <div className={styles.tabs} role="group" aria-label="리더보드 보기">{([["league", "리그 순위"], ["stats", "개인 기록"], ["elo", "Elo 레이팅"]] as const).map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} className={tab === id ? styles.selectedTab : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
    {tab === "elo" && <section className={styles.panel} aria-label="Elo 레이팅"><ArenaElo /></section>}
    {tab === "league" && <section className={styles.panel}><p className={styles.description}>리그 순위와 승점은 아직 제공되지 않습니다.</p><div className={styles.tableWrap}><table className={styles.table}><thead><tr>{["순위", "모델", "회사", "승 / 무 / 패", "승률", "최근 5경기", "승점"].map(title => <th key={title}>{title}</th>)}</tr></thead><tbody><tr><td colSpan={7} className={styles.leagueEmpty}>등록된 공식 리그가 없습니다.</td></tr></tbody></table></div></section>}
    {tab === "stats" && <RecentRecords />}
  </div>;
}

function RecentRecords() {
  const { data, isLoading, isError } = useArenaMatches({ limit: 100 });
  const rows = data && modelRecords(data.matches);
  return <section className={styles.panel}>
    <div className={styles.metrics}>{["평균 ACPL", "블런더율", "탁월한 수", "블런더 개수"].map(metric => <div key={metric}><h3>{metric}</h3><p>집계 정보가 제공되지 않습니다.</p></div>)}</div>
    <h2>최근 대국 표본</h2>
    <p className={styles.description}>최근 최대 100개 대국의 참여 횟수와 완료된 대국의 승 / 무 / 패입니다. 전체 기록이나 공식 순위가 아닙니다. 중단, 호출 한도 및 한 수 실험은 승 / 무 / 패에서 제외합니다.</p>
    {isLoading && <p className={styles.empty}>대국을 불러오는 중입니다.</p>}
    {isError && <p className={styles.empty} role="alert">대국을 불러오지 못했습니다.</p>}
    {rows?.length === 0 && <p className={styles.empty}>표시할 대국 기록이 없습니다.</p>}
    {rows && rows.length > 0 && <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead><tr><th>모델</th><th>평가 방식</th><th>대국 참여</th><th>승 / 무 / 패</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={`${row.model}:${row.category}`}>
          <td><span className={styles.tableModel}><ModelIcon model={row.model} />{row.model}</span></td>
          <td>{row.category}</td><td>{row.games}</td><td>{row.wins} / {row.draws} / {row.losses}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>;
}
