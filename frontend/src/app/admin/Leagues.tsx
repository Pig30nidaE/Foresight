import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { arenaAdmin } from "@/features/arena/admin/client";
import { modelName } from "@/features/arena/data/format";
import type { AdminLeague, ArenaModel, LeagueInput } from "@/features/arena/data/types";
import LeagueSchedule, { addDays, dailyRate, dayLabel, koreanToday, leagueToday } from "@/shared/components/arena/LeagueSchedule";
import { DateTime, ExternalLink, Notice, PageHeading, Pair, ReadState, RefreshButton, Sheet, Status, matchHref, matchReason, retryRead, useModels } from "./console-shared";
import styles from "./admin.module.css";

const leaguesKey = ["arena-admin", "leagues"] as const;
const MAX_TEAMS = 20;
const MAX_DAYS = 92;

/** Games still to be played, including the ones waiting to continue. */
function openGames(league: AdminLeague) {
  return league.remaining + league.running + league.queued + league.stopped.filter(match => match.retry_at).length;
}

function LeagueStatus({ league }: { league: AdminLeague }) {
  if (league.status === "running" && league.starts_on > leagueToday(league.starts_at)) return <Status tone="info">{league.starts_on === koreanToday() ? "오늘" : dayLabel(league.starts_on)} {league.starts_at} 시작 예정</Status>;
  if (league.status === "draft") return <Status tone="neutral">시작 전</Status>;
  if (!openGames(league)) return league.stopped.some(match => match.held) ? <Status tone="warn">확인 필요</Status> : <Status tone="good">종료</Status>;
  return league.status === "paused" ? <Status tone="warn">{league.running ? "일시정지 · 두던 경기만 진행" : "일시정지"}</Status> : <Status tone="live">자동 진행 중</Status>;
}

function LeagueEditor({ league, models, onSaved, onClose }: { league?: AdminLeague; models: ArenaModel[]; onSaved: () => void; onClose: () => void }) {
  const [initial] = useState<LeagueInput>(() => league
    ? { name: league.name, models: league.models, games_per_pair: league.games_per_pair, benchmark: league.benchmark, starts_on: league.starts_on, ends_on: league.ends_on, starts_at: league.starts_at, openings: league.openings }
    : { name: "", models: [], games_per_pair: 1, benchmark: "timed", starts_on: koreanToday(), ends_on: addDays(koreanToday(), 6), starts_at: "09:00", openings: [] });
  const [form, setForm] = useState(initial);
  const [choosing, setChoosing] = useState(initial.openings.length > 0);
  const openings = useQuery({ queryKey: ["arena-admin", "openings"], queryFn: ({ signal }) => arenaAdmin.listOpenings(signal), enabled: choosing, staleTime: 3_600_000, retry: retryRead });
  const listed = openings.data?.openings ?? [];
  // A chosen opening may have left the popular 30 since.
  const openingChoices = [...listed, ...initial.openings.filter(name => !listed.some(item => item.name === name)).map(name => ({ name, eco: "", rank: 0, line: "" }))];
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const dirty = JSON.stringify(form) !== JSON.stringify(initial);
  const games = form.models.length * (form.models.length - 1) / 2 * form.games_per_pair;
  const started = !!league?.started_at;
  const day = leagueToday(form.starts_at || "00:00");
  const first = form.starts_on > day ? form.starts_on : day;
  const days = form.starts_on && form.ends_on ? Math.max(1, (Date.parse(form.ends_on) - Date.parse(first)) / 86_400_000 + 1) : 0;
  const rate = !days || !games ? "" : games < days ? "하루 1판" : dailyRate([Math.floor(games / days), Math.ceil(games / days)]);
  // Teams of this league stay listed even after they are switched off.
  const choices = models.filter(model => model.enabled || initial.models.includes(model.id));
  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !dirty) return;
    if (league?.status === "running" && !window.confirm("진행 중인 리그입니다. 저장하면 바뀐 팀으로 남은 경기를 바로 이어 갑니다. 저장할까요?")) return;
    setError(null); setSaving(true);
    try {
      if (league) await arenaAdmin.updateLeague(league.id, form);
      else await arenaAdmin.createLeague(form);
      onSaved();
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <Sheet title={league ? "리그 수정" : "새 리그"} subtitle="저장만으로는 경기를 시작하지 않습니다." busy={saving} dirty={dirty} onClose={onClose}>
    <form onSubmit={save}>
      <fieldset className={styles.fields} disabled={saving}>
        <label className={styles.formField}>리그 이름<input required maxLength={100} value={form.name} onChange={event => setForm({ ...form, name: event.target.value })} /></label>
        <fieldset className={styles.fields}>
          <legend className={styles.formField}>참가 팀 ({form.models.length})</legend>
          <div className={styles.teamChoices}>{choices.map(model => <label key={model.id} className={styles.checkField}>
            <input type="checkbox" checked={form.models.includes(model.id)} disabled={!form.models.includes(model.id) && form.models.length >= MAX_TEAMS}
              onChange={event => setForm({ ...form, models: event.target.checked ? [...form.models, model.id] : form.models.filter(id => id !== model.id) })} />
            {modelName(model.id)}{!model.enabled && " (사용 불가)"}
          </label>)}</div>
          {!choices.length && <p className={styles.muted}>사용할 수 있는 모델이 없습니다. 모델 메뉴에서 먼저 활성화하세요.</p>}
        </fieldset>
        <div className={styles.twoColumns}>
          <label className={styles.formField}>상대마다<select value={form.games_per_pair} onChange={event => setForm({ ...form, games_per_pair: Number(event.target.value) as 1 | 2 })}>
            <option value={1}>1판</option><option value={2}>2판 (흑백 교대)</option>
          </select></label>
          <label className={styles.formField}>시간<select value={form.benchmark} disabled={started} onChange={event => setForm({ ...form, benchmark: event.target.value as LeagueInput["benchmark"] })}>
            <option value="timed">각자 1시간</option><option value="strength">무한 시간</option>
          </select></label>
        </div>
        <div className={styles.twoColumns}>
          <label className={styles.formField}>시작일<input type="date" required value={form.starts_on} onChange={event => setForm({ ...form, starts_on: event.target.value })} /></label>
          <label className={styles.formField}>종료일<input type="date" required min={form.starts_on} max={form.starts_on && addDays(form.starts_on, MAX_DAYS - 1)} value={form.ends_on} onChange={event => setForm({ ...form, ends_on: event.target.value })} /></label>
        </div>
        <label className={styles.formField}>매일 시작 시각 (한국 시간)<input type="time" required value={form.starts_at} onChange={event => setForm({ ...form, starts_at: event.target.value })} /></label>
        <label className={styles.formField}>오프닝<select value={choosing ? "chosen" : "random"} onChange={event => {
          setChoosing(event.target.value === "chosen");
          if (event.target.value === "random") setForm({ ...form, openings: [] });
        }}>
          <option value="random">무작위 (인기 30개에서 추첨)</option><option value="chosen">직접 고르기</option>
        </select></label>
        {choosing && <fieldset className={styles.fields}>
          <legend className={styles.formField}>사용할 오프닝 ({form.openings.length})</legend>
          <ReadState query={openings} label="오프닝" />
          <div className={styles.openingChoices}>{openings.data && openingChoices.map(item => <label key={item.name} className={styles.checkField}>
            <input type="checkbox" checked={form.openings.includes(item.name)}
              onChange={event => setForm({ ...form, openings: event.target.checked ? [...form.openings, item.name] : form.openings.filter(name => name !== item.name) })} />
            <span>{item.name}<small>{[item.eco, item.line].filter(Boolean).join(" · ")}</small></span>
          </label>)}</div>
        </fieldset>}
        {games > 0 && <p role="status"><strong>모두 {games}판{!started && rate && ` · ${days}일 동안 ${rate}`}</strong></p>}
        <p className={styles.muted}>{started ? "남은 경기를 남은 날에 고르게 다시 나눕니다. " : "매일 이 시각부터 그날 경기를 시작하고, 이미 지난 시각이면 리그를 시작하는 즉시 둡니다. "}{!choosing ? "오프닝은 경기마다 다르게 뽑습니다." : form.openings.length === 1 ? "모든 경기를 이 오프닝으로 둡니다." : "고른 오프닝을 경기마다 고르게 돌아가며 씁니다."}{started && " 뺀 팀이 이미 둔 경기는 순위표에 남습니다."}</p>
        <Notice error={error} />
        <div><button type="submit" className={styles.primary} disabled={!dirty || !form.name.trim() || form.models.length < 2 || (choosing && !form.openings.length)}>{saving ? "저장 중…" : "리그 저장"}</button></div>
      </fieldset>
    </form>
  </Sheet>;
}

function LeagueCard({ league, models, arenaBase, onEdit }: { league: AdminLeague; models?: ArenaModel[]; arenaBase: string; onEdit: () => void }) {
  const client = useQueryClient();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const open = openGames(league);
  const total = league.finished + league.stopped.filter(match => !match.retry_at).length + open;
  const upcoming = league.schedule.filter(day => day.date >= leagueToday(league.starts_at));
  const off = models ? league.models.filter(id => !models.some(model => model.id === id && model.enabled)) : [];
  async function act(action: () => Promise<AdminLeague>) {
    if (pending) return;
    setPending(true); setError(null);
    try { await action(); }
    catch (err) { setError(err); }
    finally { await client.invalidateQueries({ queryKey: leaguesKey }); setPending(false); }
  }
  function start() {
    if (window.confirm(`남은 ${open}판을 ${dayLabel(league.ends_on)}까지 서버가 자동으로 둡니다${upcoming.length ? ` (${dailyRate(upcoming.map(day => day.games))})` : ""}. 모델 호출 요금이 발생합니다. 시작할까요?`)) void act(() => arenaAdmin.setLeagueStatus(league.id, "running"));
  }
  return <section className={styles.balance} aria-label={league.name}>
    <header><b>{league.name}</b><LeagueStatus league={league} /></header>
    <strong>{league.finished}<small> / {total}판 종료{league.running > 0 && ` · ${league.running}판 진행 중`}</small></strong>
    <progress max={total || 1} value={league.finished} aria-label={`${league.name} 진행률`} />
    <p className={styles.muted}>{league.models.map(modelName).join(", ")}</p>
    <p className={styles.muted}>{dayLabel(league.starts_on)}~{dayLabel(league.ends_on)} 매일 {league.starts_at}{upcoming.length > 0 && ` · ${dailyRate(upcoming.map(day => day.games))}`} · 상대마다 {league.games_per_pair}판 · {league.benchmark === "timed" ? "각자 1시간" : "무한 시간"}</p>
    <p className={styles.muted}>오프닝: {league.openings.length ? league.openings.join(", ") : "무작위 (인기 30개)"}</p>
    {league.ends_on < leagueToday(league.starts_at) && league.remaining > 0 && <p className={styles.muted}>종료일이 지나 남은 경기를 나누지 않고 진행합니다. 종료일을 늦추면 다시 나눕니다.</p>}
    {league.schedule.length > 0 && <LeagueSchedule days={league.schedule} startsAt={league.starts_at} />}
    {off.length > 0 && <p className={styles.muted}>사용할 수 없어 기다리는 팀: {off.map(modelName).join(", ")}</p>}
    {league.stopped.length > 0 && <ul className={styles.list} aria-label="중단된 경기">{league.stopped.map(match => <li key={match.id} className={styles.stoppedGame}>
      <div><strong><Pair white={match.white} black={match.black} /></strong>
        <small className={styles.rowAside}>{match.reason ? matchReason(match.reason) : "중단"}{match.retry_at ? <> · <DateTime value={match.retry_at} /> 이후 자동으로 이어 둡니다</>
          : match.held && ` · ${modelName(match.held)}의 다른 경기를 멈췄습니다`}</small></div>
      <div className={styles.actions}>
        <ExternalLink href={matchHref(arenaBase, match.id)}>보기</ExternalLink>
        {match.resumable && <button type="button" className={styles.textButton} disabled={pending} onClick={() => void act(() => arenaAdmin.continueLeagueMatch(league.id, match.id, "resume"))}>이어 두기</button>}
        {!match.retry_at && <button type="button" className={styles.textButton} disabled={pending} onClick={() => { if (window.confirm("이 경기를 처음부터 다시 둘까요? 요금이 다시 발생합니다.")) void act(() => arenaAdmin.continueLeagueMatch(league.id, match.id, "replay")); }}>처음부터 다시</button>}
      </div>
    </li>)}</ul>}
    <div className={styles.actions}>
      {league.status === "running"
        ? open > 0 && <button type="button" className={styles.secondary} disabled={pending} onClick={() => void act(() => arenaAdmin.setLeagueStatus(league.id, "paused"))}>일시정지</button>
        : <button type="button" className={styles.primary} disabled={pending || !open} onClick={start}>{league.status === "draft" ? "리그 시작" : "다시 진행"}</button>}
      <button type="button" className={styles.secondary} disabled={pending || !models} onClick={onEdit}>수정</button>
    </div>
    <Notice error={error} />
  </section>;
}

export function Leagues({ arenaBase }: { arenaBase: string }) {
  const client = useQueryClient();
  const models = useModels();
  const query = useQuery({ queryKey: leaguesKey, queryFn: ({ signal }) => arenaAdmin.listLeagues(signal), refetchInterval: 5000, retry: retryRead });
  const [editing, setEditing] = useState<AdminLeague | "new" | null>(null);
  const leagues = query.data?.leagues;
  return <div className={styles.workspace}>
    <PageHeading title="리그" detail="정한 기간에 경기를 고르게 나눠 서버가 자동으로 진행합니다. 한 팀은 한 번에 한 판만 둡니다."
      action={<button type="button" className={styles.primary} disabled={!models.data || models.isError} onClick={() => setEditing("new")}><Plus size={16} aria-hidden="true" />새 리그</button>} />
    <div className={styles.toolbar}><ExternalLink href={`${arenaBase}/league`}>공개 리그 화면</ExternalLink><div className={styles.toolbarEnd}><RefreshButton busy={query.isFetching} onClick={() => { void query.refetch(); void models.refetch(); }} /></div></div>
    <ReadState query={models} label="모델" />
    <ReadState query={query} label="리그" />
    {leagues && (leagues.length ? leagues.map(league => <LeagueCard key={league.id} league={league} models={models.data?.models} arenaBase={arenaBase} onEdit={() => setEditing(league)} />)
      : <p className={styles.empty}>등록한 리그가 없습니다. 새 리그에서 참가 팀을 고르세요.</p>)}
    {editing && models.data && <LeagueEditor league={editing === "new" ? undefined : editing} models={models.data.models} onClose={() => setEditing(null)}
      onSaved={() => { setEditing(null); void client.invalidateQueries({ queryKey: leaguesKey }); }} />}
  </div>;
}
