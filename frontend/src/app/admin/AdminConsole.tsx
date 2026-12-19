"use client";

import { useEffect, useRef, useState } from "react";
import { Activity, ArrowRight, CalendarDays, CircleAlert, Clock3, Cpu, FileText, LayoutDashboard, LogOut, Network, ShieldCheck, Swords } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { ADMIN_SESSION_ENDED, arenaAdmin } from "@/features/arena/admin/client";
import AdminLogin from "./AdminLogin";
import { modelRecords } from "@/features/arena/data/selectors";
import type { Provider } from "@/features/arena/data/types";
import { DateTime, ExternalLink, MatchStatus, Notice, Pair, ReadState, RefreshButton, SectionHeading, matchHref, matchReason, useMatches, useModels, useProviders, useSchedules, type MatchFilter, type ModelFilter } from "./console-shared";
import { Models, Providers } from "./Models";
import { Matches, Rules, Schedules } from "./Operations";
import { BookOpen } from "lucide-react";
import { OpeningCollection } from "./OpeningCollection";
import styles from "./admin.module.css";

const nav = [
  { id: "overview", label: "개요", icon: LayoutDashboard },
  { id: "matches", label: "대국", icon: Swords },
  { id: "schedules", label: "일정", icon: CalendarDays },
  { id: "openings", label: "오프닝", icon: BookOpen },
  { id: "models", label: "모델", icon: Cpu },
  { id: "providers", label: "제공자", icon: Network },
  { id: "rules", label: "규칙", icon: FileText },
] as const;
type View = { id: typeof nav[number]["id"]; matchFilter?: MatchFilter; modelFilter?: ModelFilter; provider?: Provider; register?: boolean; missingOnly?: boolean };
type Navigate = (view: View) => void;

function Overview({ arenaBase, navigate }: { arenaBase: string; navigate: Navigate }) {
  const models = useModels();
  const providers = useProviders();
  const active = useMatches("active");
  const recent = useMatches("all", 0, 40);
  const schedules = useSchedules();
  const available = models.data?.models.reduce((sum, item) => sum + Number(item.enabled), 0);
  const blocked = models.data?.models.filter(item => item.active && !item.enabled).length;
  const configured = providers.data?.providers.reduce((sum, item) => sum + Number(item.key_configured), 0);
  const missing = providers.data && configured != null ? providers.data.providers.length - configured : undefined;
  const queue = active.data?.matches;
  const running = queue?.filter(item => item.status === "running").length;
  const waiting = queue?.filter(item => item.status === "queued").length;
  const latest = recent.data?.matches;
  const interruptions = latest?.filter(item => item.status === "interrupted" && item.reason !== "operator_cancelled");
  const drafts = schedules.data?.schedules.filter(item => item.status === "draft").length;
  const metrics = [
    { icon: Activity, label: "진행 중", value: running, approximate: active.data?.has_more && waiting === 0, note: "현재 대국", view: { id: "matches", matchFilter: "running" } },
    { icon: Clock3, label: "대기 중", value: active.data?.has_more && waiting === 0 ? undefined : waiting, approximate: active.data?.has_more, note: "대기열", view: { id: "matches", matchFilter: "queued" } },
    { icon: Cpu, label: "사용 가능 모델", value: available, note: models.data && `등록 ${models.data.models.length}개`, view: { id: "models", modelFilter: "enabled" } },
    { icon: Network, label: "설정된 제공자", value: configured, note: providers.data && `전체 ${providers.data.providers.length}개`, view: { id: "providers" } },
  ] as const;
  const attention = [
    { count: blocked, title: "활성화 요청 후 사용 불가", caption: "모델", view: { id: "models", modelFilter: "blocked" } },
    { count: interruptions?.length, title: "예기치 않은 대국 중단", caption: "최근 40판 내", view: { id: "matches", matchFilter: "interrupted" } },
  ] as const;
  const checks = [
    { count: missing, title: "미설정", caption: "제공자", view: { id: "providers", missingOnly: true } },
    { count: drafts, title: "일정 초안", caption: "첫 페이지 기준", view: { id: "schedules" } },
  ] as const;
  const [showRecords, setShowRecords] = useState(false);
  const records = showRecords && latest ? modelRecords(latest) : undefined;
  const fetching = models.isFetching || providers.isFetching || active.isFetching || recent.isFetching || schedules.isFetching;
  return <div className={styles.workspace}>
    <header className={`${styles.pageHeading} ${styles.overviewHeading}`}>
      <div><p className={styles.eyebrow}>ARENA OPERATIONS</p><h1>운영 현황</h1><p className={styles.muted}>대국 대기열, 모델 가용 상태, 공개 일정</p></div>
      <RefreshButton busy={fetching} onClick={() => { void models.refetch(); void providers.refetch(); void active.refetch(); void recent.refetch(); void schedules.refetch(); }} />
    </header>
    <section className={styles.metrics} aria-label="운영 지표">
      {metrics.map(({ icon: Icon, label, value, note, view, ...metric }) => <button type="button" key={label} className={styles.metric} onClick={() => navigate(view)}>
        <span className={styles.metricLabel}><Icon size={15} aria-hidden="true" />{label}</span>
        <strong>{value ?? "—"}{value != null && "approximate" in metric && metric.approximate && "+"}</strong>
        {note && <small>{note}</small>}<ArrowRight className={styles.metricArrow} size={15} aria-hidden="true" />
      </button>)}
    </section>
    <div className={styles.overviewGrid}>
      <section aria-label="운영 점검" className={styles.overviewAttention}>
        <SectionHeading>운영 점검</SectionHeading>
        <ReadState query={models} label="모델" /><ReadState query={providers} label="제공자" /><ReadState query={schedules} label="일정" />
        {attention.every(item => item.count === 0) && !models.isError && !recent.isError && <p className={styles.clear}><ShieldCheck size={17} aria-hidden="true" />집계 범위 내 중단·차단 없음</p>}
        <ul className={styles.list}>{[...attention.filter(item => item.count), ...checks.filter(item => item.count)].map(item => <li key={item.title}>
          <button type="button" className={styles.attentionRow} onClick={() => navigate(item.view)}>
            <CircleAlert size={16} aria-hidden="true" /><span><strong>{item.title}</strong><small>{item.caption}</small></span><b>{item.count}</b><ArrowRight size={14} aria-hidden="true" />
          </button>
        </li>)}</ul>
        <div className={styles.queue}>
          <SectionHeading action={<button type="button" className={styles.textButton} onClick={() => navigate({ id: "matches", matchFilter: "active" })}>목록<ArrowRight size={15} aria-hidden="true" /></button>}>진행·대기 대국</SectionHeading>
          <ReadState query={active} label="대기열" />
          {queue && (queue.length ? <ul className={styles.list}>{queue.slice(0, 3).map(match => <li key={match.id}>
            <a className={styles.queueRow} href={matchHref(arenaBase, match.id)}><strong><Pair white={match.white} black={match.black} /></strong><MatchStatus status={match.status} /></a>
          </li>)}</ul> : <p className={styles.empty}>진행 중이거나 대기 중인 대국이 없습니다.</p>)}
        </div>
      </section>
      <section aria-label="최근 대국" className={styles.overviewActivity}>
        <SectionHeading action={<button type="button" className={styles.textButton} onClick={() => navigate({ id: "matches" })}>전체 대국<ArrowRight size={15} aria-hidden="true" /></button>}>최근 대국</SectionHeading>
        <ReadState query={recent} label="최근 대국" />
        {latest && (latest.length ? <ul className={styles.list}>{latest.slice(0, 6).map(match => <li key={match.id}>
          <a className={styles.activityRow} href={matchHref(arenaBase, match.id)}>
            <span><strong><Pair white={match.white} black={match.black} /></strong><DateTime value={match.created_at} /></span>
            <span><MatchStatus status={match.status} />{match.reason && match.status === "interrupted" && <small className={styles.rowAside}>{matchReason(match.reason)}</small>}</span>
            <ArrowRight className={styles.metricArrow} size={16} aria-hidden="true" />
          </a>
        </li>)}</ul> : <p className={styles.empty}>아직 기록된 대국이 없습니다.</p>)}
        <div className={styles.overviewFoot}><span className={styles.muted}>KST</span><button type="button" className={styles.textButton} onClick={() => navigate({ id: "matches", matchFilter: "active" })}>진행·대기 대국<ArrowRight size={15} aria-hidden="true" /></button></div>
      </section>
    </div>
    <details className={styles.records} onToggle={event => setShowRecords(event.currentTarget.open)}>
      <summary>최근 대국 표본 전적</summary>
      <p className={styles.muted}>최근 최대 40판 기준 · 전체 전적이나 Elo가 아닙니다.</p>
      {records && (records.length ? <div className={styles.tableWrap} tabIndex={0} aria-label="최근 대국 표본 전적">
        <table><thead><tr><th scope="col">모델</th><th scope="col">평가 방식</th><th scope="col">대국</th><th scope="col">승</th><th scope="col">무</th><th scope="col">패</th></tr></thead>
          <tbody>{records.map(row => <tr key={`${row.model}:${row.category}`}><th scope="row">{row.model}</th><td>{row.category}</td><td>{row.games}</td><td>{row.wins}</td><td>{row.draws}</td><td>{row.losses}</td></tr>)}</tbody>
        </table>
      </div> : <p className={styles.empty}>집계할 전적이 없습니다.</p>)}
    </details>
  </div>;
}

export default function AdminConsole({ arenaBase, newMatchHref, expiresAt }: {
  arenaBase: string; newMatchHref: string; expiresAt: number;
}) {
  const client = useQueryClient();
  const [ended, setEnded] = useState(false);
  const peers = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    if (ended) {
      client.clear();
      return;
    }
    const end = () => setEnded(true);
    const checkExpiry = () => { if (Date.now() >= expiresAt) end(); };
    const timer = window.setTimeout(end, Math.max(0, expiresAt - Date.now()));
    const channel = new BroadcastChannel(ADMIN_SESSION_ENDED);
    peers.current = channel;
    channel.onmessage = end;
    window.addEventListener(ADMIN_SESSION_ENDED, end);
    document.addEventListener("visibilitychange", checkExpiry);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener(ADMIN_SESSION_ENDED, end);
      document.removeEventListener("visibilitychange", checkExpiry);
      peers.current = null;
      channel.close();
    };
  }, [client, ended, expiresAt]);
  const [view, setView] = useState<View>({ id: "overview" });
  const [logoutError, setLogoutError] = useState<unknown>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const main = useRef<HTMLElement>(null);
  const shouldFocus = useRef(false);
  const current = nav.find(item => item.id === view.id)!;
  useEffect(() => {
    if (shouldFocus.current) {
      main.current?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }, [view]);
  function navigate(destination: View) {
    shouldFocus.current = true;
    setView(destination);
  }
  async function logout() {
    setLogoutError(null); setLoggingOut(true);
    try {
      await arenaAdmin.logout();
      peers.current?.postMessage("logout");
      setEnded(true);
    } catch (err) {
      setLogoutError(err);
      setLoggingOut(false);
    }
  }
  if (ended) return <AdminLogin configured />;
  return <div className={styles.shell} data-console>
    <header className={styles.header}>
      <div className={styles.brand}><span className={styles.brandIcon}><Swords size={19} aria-hidden="true" /></span><span><strong>Foresight <b>Arena</b></strong><small>운영 콘솔</small></span></div>
      <div className={styles.headerActions}>
        <ExternalLink href={arenaBase}>Arena</ExternalLink>
        <button type="button" className={styles.textButton} disabled={loggingOut} onClick={() => void logout()}><LogOut size={15} aria-hidden="true" />{loggingOut ? "로그아웃 중…" : "로그아웃"}</button>
      </div>
    </header>
    <div className={styles.layout}>
      <nav className={styles.nav} aria-label="운영 메뉴">
        {nav.map(({ id, label, icon: Icon }) => <button type="button" key={id} aria-current={view.id === id ? "page" : undefined} onClick={() => navigate({ id })}><Icon size={16} aria-hidden="true" />{label}</button>)}
      </nav>
      <main className={styles.content} id="main-content" ref={main} tabIndex={-1} aria-label={current.label}>
        <Notice error={logoutError} />
        {view.id === "overview" && <Overview arenaBase={arenaBase} navigate={navigate} />}
        {view.id === "matches" && <Matches key={view.matchFilter ?? "all"} arenaBase={arenaBase} newMatchHref={newMatchHref} initialStatus={view.matchFilter} />}
        {view.id === "schedules" && <Schedules arenaBase={arenaBase} />}
        {view.id === "openings" && <OpeningCollection />}
        {view.id === "models" && <Models key={`${view.modelFilter}:${view.provider}:${view.register}`} initialFilter={view.modelFilter} initialProvider={view.provider} startRegistration={view.register} />}
        {view.id === "providers" && <Providers key={view.missingOnly ? "missing" : "all"} missingOnly={view.missingOnly} addModel={provider => navigate({ id: "models", provider, register: true })} showModels={provider => navigate({ id: "models", provider })} />}
        {view.id === "rules" && <Rules />}
      </main>
    </div>
  </div>;
}
