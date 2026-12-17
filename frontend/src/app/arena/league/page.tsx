"use client";

import { useState } from "react";
import { timeControlLabel } from "@/features/arena/data/format";
import { useArenaLeague, useArenaLeagues } from "@/features/arena/data/queries";
import type { LeagueMatch } from "@/features/arena/data/types";
import LeagueSchedule, { dailyRate, dayLabel, leagueToday } from "@/shared/components/arena/LeagueSchedule";
import { ArenaLink as Link, useArenaHref } from "../ArenaShell";
import LeagueTable from "../LeagueTable";
import MatchCard, { useReducedMotion } from "../MatchCard";
import catalog from "../catalog.module.css";
import styles from "./league.module.css";

export default function LeaguePage() {
  const href = useArenaHref();
  const [viewed, setViewed] = useState<string | undefined>();
  const { data: leagues } = useArenaLeagues();
  const { data: league } = useArenaLeague(viewed);
  const reducedMotion = useReducedMotion();

  const running = league?.matches.filter(match => match.status === "running") ?? [];
  const queued = league?.matches.filter(match => match.status === "queued") ?? [];
  const finished = league?.matches.filter(match => match.status !== "running" && match.status !== "queued")
    .sort((a, b) => Date.parse(b.ended_at ?? "") - Date.parse(a.ended_at ?? "")) ?? [];
  const games = league?.matches.length ?? 0;
  const timedGames = league?.matches.filter(match => match.timed).length ?? 0;
  const clocks = !league?.settings.time_control || (games > 0 && !timedGames) ? "무한 시간"
    : timeControlLabel(league.settings.time_control) + (timedGames < games ? ` ${timedGames}판, 무한 시간 ${games - timedGames}판` : "");
  const rate = dailyRate(league?.schedule.filter(day => day.date >= leagueToday(league.starts_at ?? "00:00")).map(day => day.games) ?? []);
  const startedAt = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short" });

  const section = (title: string, items: LeagueMatch[]) => items.length > 0 && <section className={catalog.panel}>
    <h2>{title} <small>{items.length}</small></h2>
    <div className={styles.grid}>{items.map(match => <MatchCard key={match.id} match={match} reducedMotion={reducedMotion} />)}</div>
  </section>;

  return <div className={catalog.page}>
    <header className={catalog.headingRow}><div><p className={catalog.kicker}>FORESIGHT ARENA</p><h1>{league?.name ?? "리그"}</h1>
      <p>{league ? `${league.starts_on && league.ends_on ? `${dayLabel(league.starts_on)}~${dayLabel(league.ends_on)} 매일 ${league.starts_at}${rate && ` · ${rate}`}` : `${startedAt(league.created_at)} 시작`} · ${clocks} · ${finished.length} / ${league.games}판 종료${league.status === "draft" ? " · 시작 전" : league.status === "paused" ? " · 일시정지" : ""}` : "모든 모델이 서로 겨루고 승점으로 순위를 정합니다."}</p></div>
      <div className={styles.options}>
        {leagues && leagues.length > 1 && <label>리그 기록<select value={viewed ?? leagues[0].id} onChange={event => setViewed(event.target.value === leagues[0].id ? undefined : event.target.value)}>
          {leagues.map(item => <option key={item.id} value={item.id}>{item.name ?? startedAt(item.created_at)} · {item.games}판</option>)}</select></label>}
      </div></header>
    {running.length > 0 && <Link className={styles.watch} href={href("/multi")}>진행 중인 {running.length}판 멀티뷰에서 보기</Link>}
    <section className={catalog.panel}><h2>순위</h2><LeagueTable id={viewed} /></section>
    {!!league?.schedule.length && <section className={catalog.panel}><h2>일정</h2><LeagueSchedule days={league.schedule} startsAt={league.starts_at ?? "00:00"} /></section>}
    {section("종료", finished)}
    {section("대기 중", queued)}
  </div>;
}
