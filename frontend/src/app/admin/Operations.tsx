import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, Plus } from "lucide-react";
import { arenaAdmin } from "@/features/arena/admin/client";
import { modelName, promptOptions, timeControlLabel } from "@/features/arena/data/format";
import type { ArenaModel, MatchSummary, RulesDocument, Schedule, ScheduleInput } from "@/features/arena/data/types";
import { DateTime, ExternalLink, MatchStatus, Notice, PageHeading, Pagination, Pair, ReadState, RefreshButton, ScheduleStatus, Sheet, isActiveMatch, matchFilters, matchHref, matchKey, matchReason, retryRead, rulesKey, scheduleKey, scheduleLabels, useMatches, useModels, useSchedules, type MatchFilter } from "./console-shared";
import styles from "./admin.module.css";

function matchKind(match: MatchSummary) {
  return match.mode === "position" ? "한 수 비교" : match.mode === "paired" ? "짝 대국" : match.mode === "league" ? "리그" : "일반 대국";
}

function matchResult(result: MatchSummary["result"]) {
  return result === "1-0" ? "1–0" : result === "0-1" ? "0–1" : result === "1/2-1/2" ? "½–½" : result && result !== "*" ? result : "—";
}

function MatchDetails({ match, arenaBase, stale, onClose, onCancelled }: { match: MatchSummary; arenaBase: string; stale: boolean; onClose: () => void; onCancelled: (match: MatchSummary) => void }) {
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);
  async function stop() {
    if (!confirm || pending || stale || !isActiveMatch(match)) return;
    setPending(true); setError(null);
    try {
      const response = await arenaAdmin.cancelMatch(match.id);
      onCancelled({ ...match, status: response.status, result: "*", reason: "operator_cancelled" });
      setMessage("대국을 중단했습니다."); setConfirm(false);
    } catch (err) { setError(err); setConfirm(false); }
    finally { void client.invalidateQueries({ queryKey: matchKey }); setPending(false); }
  }
  return <Sheet title="대국 상세" busy={pending} onClose={onClose}>
    <div className={styles.detailLead}><strong><Pair white={match.white} black={match.black} /></strong><MatchStatus status={match.status} /></div>
    <dl className={styles.detailList}>
      <div><dt>대국 ID</dt><dd><code>{match.id}</code></dd></div>
      <div><dt>등록 시각</dt><dd><DateTime value={match.created_at} /> <small>KST</small></dd></div>
      <div><dt>결과</dt><dd>{matchResult(match.result)}</dd></div>
      {match.reason && <div><dt>종료 사유</dt><dd>{matchReason(match.reason)}</dd></div>}
      <div><dt>대국 유형</dt><dd>{matchKind(match)}</dd></div>
      {match.benchmark && <div><dt>평가 방식</dt><dd>{match.benchmark === "timed" ? "시간제" : "무시계 실력 평가"}{match.time_control && ` · ${timeControlLabel(match.time_control)}`}</dd></div>}
      {match.prompt_variant && <div><dt>프롬프트</dt><dd>{promptOptions.find(option => option.id === match.prompt_variant)?.label ?? match.prompt_variant}</dd></div>}
      {match.public_analysis != null && <div><dt>해설 요청</dt><dd>{match.public_analysis ? "있음" : "없음"}</dd></div>}
    </dl>
    <div className={styles.actions}>
      <ExternalLink className={styles.secondary} href={matchHref(arenaBase, match.id)}>{isActiveMatch(match) ? "관전" : "리플레이"}</ExternalLink>
      {isActiveMatch(match) && !confirm && <button type="button" className={styles.textButton} data-tone="bad" disabled={stale} onClick={() => { setError(null); setConfirm(true); }}>대국 중단…</button>}
    </div>
    {confirm && isActiveMatch(match) && <div className={styles.confirm}>
      <p><strong>이 대국을 중단할까요?</strong></p><p className={styles.muted}>이미 발생한 비용은 취소되지 않습니다.</p>
      <div className={styles.actions}>
        <button type="button" className={styles.secondary} disabled={pending} onClick={() => setConfirm(false)}>돌아가기</button>
        <button type="button" className={styles.danger} disabled={pending || stale} onClick={() => void stop()}>{pending ? "중단 중…" : "대국 중단"}</button>
      </div>
    </div>}
    <Notice error={error} />{message && <p className={styles.success} role="status">{message}</p>}
  </Sheet>;
}

export function Matches({ arenaBase, newMatchHref, initialStatus = "all" }: { arenaBase: string; newMatchHref: string; initialStatus?: MatchFilter }) {
  const [status, setStatus] = useState(initialStatus);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<MatchSummary | null>(null);
  const query = useMatches(status, offset);
  const data = query.data?.matches;
  const selectedMatch = selected && (selected.reason === "operator_cancelled" ? selected : data?.find(match => match.id === selected.id) ?? selected);
  return <div className={styles.workspace}>
    <PageHeading title="대국" detail="대국은 Live에서 시작합니다. 모델 호출 시 비용이 발생할 수 있습니다." action={<ExternalLink className={styles.primary} href={newMatchHref}>새 대국 설정</ExternalLink>} />
    <div className={styles.toolbar}>
      <select className={styles.select} aria-label="대국 상태 필터" value={status} onChange={event => { setStatus(event.target.value as MatchFilter); setOffset(0); }}>
        {Object.entries(matchFilters).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      <div className={styles.toolbarEnd}><span className={styles.muted}>한국 시간</span><RefreshButton busy={query.isFetching} onClick={() => void query.refetch()} /></div>
    </div>
    <ReadState query={query} label="대국" />
    {data && <section aria-label="대국 목록">
      <div className={`${styles.listHead} ${styles.matchRow}`} aria-hidden="true"><span>대국</span><span>상태</span><span>결과</span><span>등록 시각</span><span /></div>
      {data.length ? <ul className={styles.list}>{data.map(match => <li key={match.id} className={`${styles.dataRow} ${styles.matchRow}`}>
        <button className={styles.rowTitle} type="button" onClick={() => setSelected(match)}>
          <span><strong><Pair white={match.white} black={match.black} /></strong><span className={styles.rowAside}>{matchKind(match)} · <code>{match.id.slice(0, 8)}</code></span></span>
        </button>
        <span><MatchStatus status={match.status} />{match.reason && match.status !== "completed" && <small className={styles.rowAside}>{matchReason(match.reason)}</small>}</span>
        <span className={styles.score}><span className={styles.srOnly}>결과: </span>{matchResult(match.result)}</span>
        <DateTime value={match.created_at} />
        <ExternalLink className={styles.watchLink} href={matchHref(arenaBase, match.id)}>{isActiveMatch(match) ? "관전" : "리플레이"}</ExternalLink>
      </li>)}</ul> : <p className={styles.empty}>{status === "all" ? "이 페이지에 대국이 없습니다." : "선택한 상태의 대국이 없습니다."}</p>}
    </section>}
    <Pagination count={data?.length ?? 0} offset={offset} next={!query.isError && query.data?.has_more} onChange={setOffset} />
    {selectedMatch && <MatchDetails arenaBase={arenaBase} match={selectedMatch} stale={query.isError || !data?.some(match => match.id === selectedMatch.id)} onClose={() => setSelected(null)} onCancelled={setSelected} />}
  </div>;
}

function scheduleForm(schedule?: Schedule): ScheduleInput {
  if (!schedule) return { white: "", black: "", scheduled_at: "", status: "draft", note: "" };
  const shifted = new Date(Date.parse(schedule.scheduled_at) + 9 * 60 * 60 * 1000);
  return { white: schedule.white, black: schedule.black, scheduled_at: shifted.toISOString().slice(0, 19), status: schedule.status, note: schedule.note };
}

function ScheduleEditor({ schedule, models, onSaved, onClose }: { schedule?: Schedule; models: ArenaModel[]; onSaved: () => void; onClose: () => void }) {
  const [initial] = useState(() => scheduleForm(schedule));
  const [form, setForm] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const changes = Object.keys(form).some(key => form[key as keyof ScheduleInput] !== initial[key as keyof ScheduleInput]);
  const unavailable = [form.white, form.black].some(id => id && !models.some(model => model.id === id && model.enabled));
  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !changes) return;
    if (initial.status === "published" || form.status === "published" || (form.status === "cancelled" && form.status !== initial.status)) {
      const question = form.status === "published" ? "이 일정을 Arena에 공개할까요? 대국은 시작하지 않습니다."
        : form.status === "cancelled" ? "이 일정을 취소 상태로 표시할까요? 진행 중인 대국은 중단되지 않습니다."
          : "공개 일정을 초안으로 전환할까요? Arena에서 더 이상 표시되지 않습니다.";
      if (!window.confirm(question)) return;
    }
    setError(null); setSaving(true);
    try {
      const payload = { ...form, scheduled_at: new Date(`${form.scheduled_at}+09:00`).toISOString() };
      if (schedule) await arenaAdmin.updateSchedule(schedule.id, payload);
      else await arenaAdmin.createSchedule(payload);
      onSaved();
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <Sheet title={schedule ? "예약 수정" : "새 예약"} subtitle="일정은 대국을 자동으로 시작하지 않습니다." busy={saving} dirty={changes} onClose={onClose}>
    <form onSubmit={save}>
      <fieldset className={styles.fields} disabled={saving}>
        <div className={styles.twoColumns}>{(["white", "black"] as const).map(side => <label className={styles.formField} key={side}>{side === "white" ? "백 모델" : "흑 모델"}
          <select required value={form[side]} onChange={event => setForm({ ...form, [side]: event.target.value })}>
            <option value="">모델 선택</option>
            {form[side] && !models.some(model => model.id === form[side]) && <option value={form[side]} disabled>{form[side]} (미등록)</option>}
            {models.map(model => <option key={model.id} value={model.id}>{model.display_name}{model.display_name !== model.id && ` · ${model.id}`}{!model.enabled ? " (사용 불가)" : ""}</option>)}
          </select>
        </label>)}</div>
        {unavailable && <p className={styles.muted}>사용할 수 없는 모델이 포함되어 있습니다. 실제 대국 전에 가용 상태를 확인하세요.</p>}
        <div className={styles.twoColumns}>
          <label className={styles.formField}>예약 시각 (KST)<input required type="datetime-local" step="1" value={form.scheduled_at} onChange={event => setForm({ ...form, scheduled_at: event.target.value })} /></label>
          <label className={styles.formField}>상태<select value={form.status} onChange={event => setForm({ ...form, status: event.target.value as Schedule["status"] })}>
            {Object.entries(scheduleLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
        </div>
        <label className={styles.formField}>메모<textarea maxLength={5000} rows={4} value={form.note} onChange={event => setForm({ ...form, note: event.target.value })} /></label>
        <Notice error={error} />
        <div><button type="submit" className={styles.primary} disabled={!changes || !form.white || !form.black || !form.scheduled_at}>{saving ? "저장 중…" : form.status === "published" ? "공개 일정 저장" : "예약 저장"}</button></div>
      </fieldset>
    </form>
  </Sheet>;
}

export function Schedules({ arenaBase }: { arenaBase: string }) {
  const client = useQueryClient();
  const models = useModels();
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);
  const [saved, setSaved] = useState(false);
  const query = useSchedules(offset);
  const schedules = query.data?.schedules;
  const modelData = models.data?.models;
  function onSaved() {
    setEditing(null); setSaved(true);
    void client.invalidateQueries({ queryKey: scheduleKey });
    void client.invalidateQueries({ queryKey: ["arena", "schedules"] });
  }
  return <div className={styles.workspace}>
    <PageHeading title="일정" detail="공개 일정 · 대국 자동 실행 없음" action={<button type="button" className={styles.primary} disabled={!modelData?.length || models.isError} onClick={() => { setEditing("new"); setSaved(false); }}><Plus size={16} aria-hidden="true" />새 예약</button>} />
    <div className={styles.toolbar}><ExternalLink href={`${arenaBase}/schedule`}>공개 일정</ExternalLink><div className={styles.toolbarEnd}><span className={styles.muted}>한국 시간</span><RefreshButton busy={query.isFetching || models.isFetching} onClick={() => { void query.refetch(); void models.refetch(); }} /></div></div>
    <ReadState query={models} label="모델" />
    {modelData?.length === 0 && <p className={styles.muted}>예약하려면 모델을 먼저 등록하세요.</p>}
    <ReadState query={query} label="일정" />
    {saved && <p className={styles.success} role="status">예약을 저장했습니다.</p>}
    {schedules && <section aria-label="예약 목록">
      <div className={`${styles.listHead} ${styles.scheduleRow}`} aria-hidden="true"><span>예약</span><span>상태</span><span>예약 시각</span><span /></div>
      {schedules.length ? <ul className={styles.list}>{schedules.map(schedule => <li key={schedule.id} className={`${styles.dataRow} ${styles.scheduleRow}`}>
        <div><strong><Pair white={schedule.white} black={schedule.black} /></strong>{schedule.note && <p className={styles.previewNote}>{schedule.note}</p>}</div>
        <ScheduleStatus status={schedule.status} /><DateTime value={schedule.scheduled_at} />
        <button type="button" className={styles.iconButton} aria-label={`${modelName(schedule.white)} 대 ${modelName(schedule.black)} 예약 수정`} disabled={!modelData || models.isError || query.isError} onClick={() => { setEditing(schedule); setSaved(false); }}><ArrowRight size={16} aria-hidden="true" /></button>
      </li>)}</ul> : <p className={styles.empty}>이 페이지에 예약이 없습니다.</p>}
    </section>}
    <Pagination count={schedules?.length ?? 0} offset={offset} next={!query.isError && query.data?.has_more} onChange={setOffset} />
    {editing && modelData && <ScheduleEditor schedule={editing === "new" ? undefined : editing} models={modelData} onClose={() => setEditing(null)} onSaved={onSaved} />}
  </div>;
}

function splitParagraphs(text: string) {
  return text.split(/\n\s*\n/).map(part => part.trim()).filter(Boolean);
}

function RulesEditor({ initial, onClose, onSaved }: { initial: RulesDocument; onClose: () => void; onSaved: (data: RulesDocument) => void }) {
  const [form, setForm] = useState(initial);
  const [texts, setTexts] = useState(() => initial.sections.map(section => section.paragraphs.join("\n\n")));
  const [selected, setSelected] = useState(-1);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const section = form.sections[selected];
  const dirty = form.title !== initial.title || form.description !== initial.description || form.sections.some((item, i) => item.title !== initial.sections[i].title || texts[i] !== initial.sections[i].paragraphs.join("\n\n"));
  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !dirty) return;
    setError(null);
    if (!form.title.trim()) { setSelected(-1); setError(new Error("문서 제목을 입력하세요.")); return; }
    const sections = form.sections.map((item, i) => ({ ...item, paragraphs: splitParagraphs(texts[i]) }));
    const invalid = sections.findIndex(item => !item.title.trim() || item.paragraphs.length === 0 || item.paragraphs.length > 30 || item.paragraphs.some(part => part.length > 5000));
    if (invalid >= 0) { setSelected(invalid); setError(new Error("섹션 제목과 본문을 확인하세요. 문단은 1~30개이며, 각 문단은 5,000자까지 입력할 수 있습니다.")); return; }
    if (!window.confirm("변경 내용을 공개 규칙에 반영할까요?")) return;
    setSaving(true);
    try { onSaved(await arenaAdmin.updateRules({ ...form, sections })); }
    catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <Sheet title="규칙 편집" subtitle="저장하면 공개 규칙 문서에 반영됩니다." dirty={dirty} busy={saving} onClose={onClose}>
    <form onSubmit={save}>
      <fieldset className={styles.fields} disabled={saving}>
        <label className={styles.formField}>편집할 항목<select value={selected} onChange={event => setSelected(Number(event.target.value))}>
          <option value={-1}>문서 제목 및 설명</option>{form.sections.map((item, i) => <option value={i} key={item.id}>{i + 1}. {item.title || initial.sections[i].title}</option>)}
        </select></label>
        {section ? <>
          <label className={styles.formField}>섹션 제목<input required maxLength={200} value={section.title} onChange={event => setForm({ ...form, sections: form.sections.map((item, i) => i === selected ? { ...item, title: event.target.value } : item) })} /></label>
          <label className={styles.formField}>본문 <span className={styles.muted}>빈 줄로 문단 구분</span><textarea required rows={13} value={texts[selected]} onChange={event => setTexts(texts.map((text, i) => i === selected ? event.target.value : text))} /></label>
        </> : <>
          <label className={styles.formField}>문서 제목<input required maxLength={200} value={form.title} onChange={event => setForm({ ...form, title: event.target.value })} /></label>
          <label className={styles.formField}>문서 설명<textarea rows={4} maxLength={5000} value={form.description} onChange={event => setForm({ ...form, description: event.target.value })} /></label>
        </>}
        <Notice error={error} />
        <div><button type="submit" className={styles.primary} disabled={!dirty}>{saving ? "저장 중…" : "규칙 공개"}</button></div>
      </fieldset>
    </form>
  </Sheet>;
}

export function Rules() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: rulesKey, queryFn: ({ signal }) => arenaAdmin.getRules(signal), retry: retryRead });
  const [editing, setEditing] = useState<RulesDocument | null>(null);
  const [saved, setSaved] = useState(false);
  function onSaved(document: RulesDocument) {
    setEditing(null); setSaved(true);
    void client.cancelQueries({ queryKey: rulesKey }).then(() => {
      client.setQueryData(rulesKey, document);
      void client.invalidateQueries({ queryKey: ["arena", "rules"] });
    });
  }
  return <div className={styles.workspace}>
    <PageHeading title="규칙" action={<button type="button" className={styles.primary} disabled={!query.data || query.isError} onClick={() => { if (query.data) { setEditing(query.data); setSaved(false); } }}>규칙 편집</button>} />
    <ReadState query={query} label="규칙" />
    {saved && <p className={styles.success} role="status">규칙을 공개했습니다.</p>}
    {query.data && <section className={styles.document} aria-label="공개 규칙">
      <header><h2>{query.data.title}</h2>{query.data.description && <p className={styles.muted}>{query.data.description}</p>}</header>
      {query.data.sections.map((section, i) => <details key={section.id} className={styles.docSection}>
        <summary><span className={styles.index}>{String(i + 1).padStart(2, "0")}</span><strong>{section.title}</strong><ChevronDown size={16} aria-hidden="true" /></summary>
        <div>{section.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}</div>
      </details>)}
    </section>}
    {editing && <RulesEditor initial={editing} onClose={() => setEditing(null)} onSaved={onSaved} />}
  </div>;
}
