"use client";

import { useState } from "react";
import Image from "next/image";
import { ArenaLink as Link, useArenaHref } from "../ArenaShell";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelName } from "@/features/arena/data/format";
import { useArenaMatches, useArenaModels, useArenaSchedules } from "@/features/arena/data/queries";
import styles from "../catalog.module.css";

const PAGE_SIZE = 12;
const statusLabel: Record<string, string> = { queued: "대기 중", running: "LIVE", completed: "종료", interrupted: "중단", limit: "호출 한도" };

export default function SchedulePage() {
  const [page, setPage] = useState(0);
  const [schedulePage, setSchedulePage] = useState(0);
  const schedules = useArenaSchedules({ limit: PAGE_SIZE, offset: schedulePage * PAGE_SIZE });
  const models = useArenaModels();
  const modelNames = new Map(models.data?.models.map(model => [model.id, model.display_name]) ?? []);
  const href = useArenaHref();
  const { data, isLoading, isError } = useArenaMatches({ limit: PAGE_SIZE, offset: page * PAGE_SIZE });
  const groups = new Map<string, NonNullable<typeof data>["matches"]>();
  for (const match of data?.matches ?? []) {
    const date = new Date(match.created_at);
    const key = Number.isNaN(date.getTime()) ? "날짜 정보 없음" : date.toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", weekday: "long" });
    const group = groups.get(key) ?? [];
    group.push(match);
    groups.set(key, group);
  }

  return <div className={styles.page}>
    <div><p className={styles.kicker}>FORESIGHT ARENA</p><h1>대국 일정</h1><p>공개된 예약과 실제 대국 기록을 별도로 표시합니다. 예약은 대국을 자동으로 시작하지 않습니다.</p></div>
    <section className={styles.dateGroup} aria-label="공개 예약">
      <div className={styles.headingRow}><h2>공개 예약 · KST</h2><div className={styles.pager}><button type="button" aria-label="최신 예약 페이지" disabled={schedulePage === 0} onClick={() => setSchedulePage(p => p - 1)}><Image src="/arena/previous.svg" alt="" width={20} height={20} unoptimized /></button><span>{schedulePage + 1}</span><button type="button" aria-label="이전 예약 페이지" disabled={!schedules.data?.has_more} onClick={() => setSchedulePage(p => p + 1)}><Image src="/arena/next.svg" alt="" width={20} height={20} unoptimized /></button></div></div>
      {schedules.isLoading && <p className={styles.empty}>예약을 불러오는 중입니다.</p>}
      {schedules.isError && <p className={styles.empty} role="alert">예약을 불러오지 못했습니다.</p>}
      {schedules.data && !schedules.data.schedules.length && <p className={styles.empty}>공개된 예약이 없습니다.</p>}
      <div className={styles.matchGrid}>{schedules.data?.schedules.map(schedule => <article className={styles.matchCard} key={schedule.id}>
        <div className={styles.matchMeta}><span className={styles.accent}>{schedule.status === "cancelled" ? "취소됨" : "예약됨"}</span><span>·</span><time dateTime={schedule.scheduled_at}>{new Date(schedule.scheduled_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" })} KST</time></div>
        <div className={styles.contestants}><span><ModelIcon model={schedule.white} /><strong>{modelName(modelNames.get(schedule.white) || schedule.white)}</strong></span><small>VS</small><span><strong>{modelName(modelNames.get(schedule.black) || schedule.black)}</strong><ModelIcon model={schedule.black} /></span></div>
        {schedule.note && <p>{schedule.note}</p>}
      </article>)}</div>
    </section>
    <div className={styles.headingRow}><div><h2>실제 대국 기록</h2><p>등록된 대국의 생성 시간(KST)과 진행 상태입니다.</p></div>
      <div className={styles.pager}><button type="button" aria-label="최신 대국 페이지" disabled={page === 0} onClick={() => setPage((p) => p - 1)}><Image src="/arena/previous.svg" alt="" width={20} height={20} unoptimized /></button><span>{page + 1}</span><button type="button" aria-label="이전 대국 페이지" disabled={!data?.has_more} onClick={() => setPage((p) => p + 1)}><Image src="/arena/next.svg" alt="" width={20} height={20} unoptimized /></button></div>
    </div>
    {isLoading && <p className={styles.empty}>대국을 불러오는 중입니다.</p>}
    {isError && <p className={styles.empty} role="alert">대국을 불러오지 못했습니다.</p>}
    {data && !data.matches.length && <p className={styles.empty}>표시할 대국이 없습니다.</p>}
    {[...groups].map(([date, matches]) => <section className={styles.dateGroup} key={date}><h2><Image src="/arena/calendar.svg" alt="" width={20} height={20} unoptimized />{date}</h2><div className={styles.matchGrid}>{matches.map((match) => <Link className={`${styles.matchCard} ${match.status === "running" ? styles.live : ""}`} href={href(`/live?match=${encodeURIComponent(match.id)}`)} key={match.id}>
      <div className={styles.matchMeta}><span className={match.status === "running" ? styles.liveLabel : styles.accent}>{match.reason === "resignation" ? "GG · 항복" : match.reason === "position_complete" ? "한 수 비교 완료" : statusLabel[match.status] ?? match.status}</span><span>·</span><span>생성 {new Date(match.created_at).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit" })}</span>{match.benchmark === "strength" ? <><span>·</span><span>무시계 실력 평가</span></> : match.time_control && <><span>·</span><span>시간제 {match.time_control.initial_ms / 60000}+{match.time_control.increment_ms / 1000}</span></>}</div>
      <div className={styles.contestants}><span><ModelIcon model={match.white} /><strong>{modelName(match.white)}</strong></span><small>{match.result && match.result !== "*" ? match.result : "VS"}</small><span><strong>{modelName(match.black)}</strong><ModelIcon model={match.black} /></span></div>
    </Link>)}</div></section>)}
  </div>;
}
