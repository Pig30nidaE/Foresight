import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { arenaAdmin, type OpeningJob, type OpeningSchedule } from "@/features/arena/admin/client";
import { DateTime, Notice, PageHeading, ReadState, RefreshButton, SectionHeading, Status, retryRead } from "./console-shared";
import styles from "./admin.module.css";

const frequencies = { off: "사용 안 함", once: "한 번", weekly: "매주", monthly: "매월" };
const statuses = {
  idle: ["neutral", "실행 전"], running: ["live", "수집 중"], succeeded: ["good", "수집 완료"],
  failed: ["bad", "수집 실패"], interrupted: ["warn", "중단됨"],
} as const;

function ScheduleEditor({ job, onSaved }: { job: OpeningJob; onSaved: () => Promise<unknown> }) {
  const [frequency, setFrequency] = useState(job.schedule.frequency);
  const next = job.next_run_at ? new Date(Date.parse(job.next_run_at) + 9 * 3_600_000).toISOString().slice(0, 16) : "";
  const [start, setStart] = useState(next);
  const save = useMutation({ mutationFn: arenaAdmin.scheduleOpenings, onSuccess: onSaved });
  const changed = frequency !== job.schedule.frequency || (frequency !== "off" && start !== next);
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({ frequency, start_at: frequency === "off" ? null : `${start}:00+09:00` });
  }
  return <form onSubmit={submit}>
    <fieldset className={styles.fields} disabled={save.isPending}>
      <SectionHeading>수집 예약</SectionHeading>
      <div className={styles.twoColumns}>
        <label className={styles.formField}>반복
          <select value={frequency} onChange={event => setFrequency(event.target.value as OpeningSchedule["frequency"])}>
            {Object.entries(frequencies).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
          </select>
        </label>
        {frequency !== "off" && <label className={styles.formField}>다음 실행 (KST)
          <input type="datetime-local" required value={start} onChange={event => setStart(event.target.value)} />
        </label>}
      </div>
      {frequency === "monthly" && <p className={styles.muted}>해당 날짜가 없는 달에는 말일에 실행합니다.</p>}
      <div className={styles.actions}>
        <button type="submit" className={styles.secondary} disabled={!changed}>{frequency === "off" ? "예약 해제" : "예약 저장"}</button>
        <span className={styles.muted}>현재: {frequencies[job.schedule.frequency]} {job.next_run_at && <DateTime value={job.next_run_at} />}</span>
      </div>
      <Notice error={save.error} />
    </fieldset>
  </form>;
}

export function OpeningCollection() {
  const query = useQuery({
    queryKey: ["arena-admin", "openings"],
    queryFn: ({ signal }) => arenaAdmin.openingPool(signal), retry: retryRead,
    refetchInterval: ({ state }) => {
      const job = state.data?.job;
      if (job?.status === "running") return 5000;
      return job?.next_run_at ? Math.min(60_000, Math.max(5000, Date.parse(job.next_run_at) - Date.now() + 1000)) : false;
    },
  });
  const refresh = () => query.refetch();
  const run = useMutation({
    mutationFn: arenaAdmin.collectOpenings,
    onSuccess: refresh,
    // The status read may wait for connectivity. Never hold back the error
    // or leave the operator's action pending until that read completes.
    onError: () => { void refresh(); },
  });
  const job = query.data?.job;
  const ranking = query.data?.ranking;
  const [tone, label] = statuses[job?.status ?? "idle"];
  return <div className={styles.workspace}>
    <PageHeading title="인기 오프닝" detail="Lichess Explorer · 수집한 순위는 다음 추첨부터 적용됩니다." action={
      <div className={styles.actions}>
        <RefreshButton busy={query.isFetching} onClick={refresh} />
        <button className={styles.primary} type="button" disabled={!job || run.isPending || job.status === "running"} onClick={() => {
          if (window.confirm("Lichess에서 오프닝 통계를 수집할까요? 대국은 시작하지 않습니다.")) run.mutate();
        }}><Download aria-hidden size={16} />지금 수집</button>
      </div>
    } />
    <ReadState query={query} label="수집 현황" />
    <Notice error={run.error} />
    {job && <div className={styles.overviewGrid}>
      <section>
        <SectionHeading action={<Status tone={tone}>{label}</Status>}>최근 실행</SectionHeading>
        <dl className={styles.detailList}>
          <div><dt>방식</dt><dd>{job.trigger ? job.trigger === "manual" ? "수동" : "예약" : "—"}</dd></div>
          <div><dt>시작 (KST)</dt><dd>{job.started_at ? <DateTime value={job.started_at} /> : "—"}</dd></div>
          <div><dt>완료 (KST)</dt><dd>{job.finished_at ? <DateTime value={job.finished_at} /> : "—"}</dd></div>
          <div><dt>최근 성공</dt><dd>{job.last_success ? <DateTime value={job.last_success} /> : "—"}</dd></div>
        </dl>
        {(job.status === "failed" || job.status === "interrupted") && <p role="status" className={styles.error}>기존 순위를 유지합니다. 서버 로그에서 수집 오류를 확인하세요.</p>}
      </section>
      <ScheduleEditor key={`${job.next_run_at}:${job.schedule.frequency}`} job={job} onSaved={refresh} />
    </div>}
    {ranking && (ranking.length ? <section>
      <SectionHeading action={<span className={styles.muted}>{ranking[0].since} – {ranking[0].until}</span>}>추첨 후보 {ranking.length}개</SectionHeading>
      <div className={styles.tableWrap} tabIndex={0} aria-label="오프닝 순위">
        <table><thead><tr><th>순위</th><th>ECO</th><th>오프닝</th><th>수순</th><th>표본</th></tr></thead>
          <tbody>{ranking.map(row => <tr key={row.rank}><td>{row.rank}</td><td>{row.eco}</td><th scope="row">{row.name}</th><td><code>{row.moves.join(" ")}</code></td><td>{row.games.toLocaleString("ko-KR")}</td></tr>)}</tbody>
        </table>
      </div>
    </section> : <p className={styles.error}>추첨 목록을 읽지 못했습니다. 다시 수집해 주세요.</p>)}
  </div>;
}
