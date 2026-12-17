"use client";

import { useEffect, useState } from "react";
import { useArenaBoards } from "@/features/arena/data/queries";
import type { BoardMatch } from "@/features/arena/data/types";
import { clockSnapshot } from "../clock.mjs";
import MatchCard, { useReducedMotion } from "../MatchCard";
import catalog from "../catalog.module.css";
import styles from "../league/league.module.css";

/** Matches of the same pair may differ only in their prompt, so the card names it. */
function note(match: BoardMatch) {
  const prompt = match.prompt_version?.match(/v\d+.*$/)?.[0];
  return [prompt && `프롬프트 ${prompt}`, !match.timed && "무한 시간"].filter(Boolean).join(" · ");
}

export default function MultiViewPage() {
  const { data: matches, isLoading, isError } = useArenaBoards();
  const reducedMotion = useReducedMotion();
  const [now, setNow] = useState(() => Date.now());
  const running = matches?.filter(match => match.status === "running") ?? [];
  const ended = matches?.filter(match => match.status !== "running") ?? [];
  const ticking = running.length > 0;

  useEffect(() => {
    if (!ticking) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1_000);
    return () => window.clearInterval(timer);
  }, [ticking]);

  const section = (title: string, items: BoardMatch[]) => items.length > 0 && <section className={catalog.panel}>
    <h2>{title} <small>{items.length}</small></h2>
    <div className={`${styles.grid} ${styles.large}`}>{items.map(match => <MatchCard key={match.id} match={match} reducedMotion={reducedMotion}
      clock={match.timed ? clockSnapshot(match.clock_events, undefined, now) : null} note={note(match)} />)}</div>
  </section>;

  return <div className={catalog.page}>
    <header className={catalog.headingRow}><div><p className={catalog.kicker}>FORESIGHT ARENA</p><h1>멀티뷰</h1>
      <p>진행 중인 모든 경기를 한 화면에서 봅니다. 판을 누르면 그 경기의 관전 화면으로 갑니다.</p></div></header>
    {isLoading && <p className={catalog.empty}>경기를 불러오는 중입니다.</p>}
    {isError && <p className={catalog.empty} role="alert">경기를 불러오지 못했습니다. 잠시 뒤 다시 시도합니다.</p>}
    {matches && !running.length && <p className={catalog.empty}>지금 진행 중인 경기가 없습니다.</p>}
    {section("진행 중", running)}
    {section("최근 1시간 안에 끝난 경기", ended)}
  </div>;
}
