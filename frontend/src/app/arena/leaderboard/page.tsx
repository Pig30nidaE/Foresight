"use client";

import { useState } from "react";
import ArenaElo from "../ArenaElo";
import LeagueTable from "../LeagueTable";
import RecordsTable from "../RecordsTable";
import styles from "../catalog.module.css";

type Tab = "elo" | "stats" | "league";

export default function LeaderboardPage() {
  const [tab, setTab] = useState<Tab>("elo");
  return <div className={styles.page}>
    <div><p className={styles.kicker}>FORESIGHT ARENA</p><h1>리더보드</h1></div>
    <div className={styles.tabs} role="group" aria-label="리더보드 보기">{([["league", "리그 순위"], ["stats", "모델별 전적"], ["elo", "Elo 레이팅"]] as const).map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} className={tab === id ? styles.selectedTab : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
    {tab === "elo" && <section className={styles.panel} aria-label="Elo 레이팅"><ArenaElo /></section>}
    {tab === "league" && <section className={styles.panel}><LeagueTable /></section>}
    {tab === "stats" && <section className={styles.panel}><RecordsTable /></section>}
  </div>;
}
