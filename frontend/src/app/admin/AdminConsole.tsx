"use client";

import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { modelReason } from "@/features/arena/data/format";
import { modelRecords } from "@/features/arena/data/selectors";
import type { ArenaModel, ModelProfileInput, ModelRegistrationInput, ModelRuntimeInput, Provider, ReasoningEffort, RulesDocument, Schedule, ScheduleInput } from "@/features/arena/data/types";
import { arenaAdmin, AdminApiError, errorMessage, type AdminProviderStatus } from "@/features/arena/admin/client";
import styles from "./admin.module.css";

type Tab = "overview" | "activation" | "models" | "providers" | "matches" | "rules" | "schedules";
const tabs: { id: Tab; label: string }[] = [
  { id: "overview", label: "개요" }, { id: "activation", label: "모델 ON/OFF" }, { id: "models", label: "모델별" }, { id: "providers", label: "프로바이더별" },
  { id: "matches", label: "대국 관리" }, { id: "rules", label: "규칙" }, { id: "schedules", label: "예약 일정" },
];
const statusLabels: Record<Schedule["status"], string> = { draft: "초안", published: "공개", cancelled: "취소" };
const pageSize = 20;

function Notice({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className={styles.error} role="alert">{errorMessage(error)} {error instanceof AdminApiError && error.status === 401 && <button type="button" className={styles.secondary} onClick={() => window.location.reload()}>다시 로그인</button>}</p>;
}

function Overview({ arenaBase, navigate }: { arenaBase: string; navigate: (tab: Tab) => void }) {
  const models = useArenaModels();
  const matches = useQuery({ queryKey: ["arena-admin", "matches", "all", 40, 0], queryFn: ({ signal }) => arenaAdmin.listMatches("all", 40, 0, signal), refetchInterval: 5000 });
  const records = modelRecords(matches.data?.matches ?? []);
  return <div className={styles.stack}>
    <div className={styles.heading}><div><p className={styles.eyebrow}>OVERVIEW</p><h1>운영 현황</h1><p className={styles.muted}>실제 등록 모델과 최근 대국을 확인합니다.</p></div><a className={styles.secondary} href={arenaBase}>Arena 열기 ↗</a></div>
    <div className={styles.row}><button className={styles.secondary} type="button" onClick={() => navigate("providers")}>프로바이더 상태</button><button className={styles.secondary} type="button" onClick={() => navigate("models")}>모델 등록 및 설정</button><button className={styles.secondary} type="button" onClick={() => navigate("matches")}>대국 관리</button></div>
    <section className={styles.panel}><h2>모델 가용 상태</h2><Notice error={models.error} />{models.isPending && <p className={styles.muted}>모델을 불러오는 중입니다.</p>}
      {models.data && <div className={styles.modelGrid}>{models.data.models.map(model => <div key={model.id} className={styles.modelTile}><div className={styles.row}><strong>{model.display_name}</strong><span className={model.enabled ? styles.good : styles.bad}>{model.enabled ? "사용 가능" : "사용 불가"}</span></div><small className={styles.muted}>{model.id}</small>{!model.enabled && <p className={styles.muted}>{modelReason(model.reason)}</p>}</div>)}</div>}
    </section>
    <section className={styles.panel}><div className={styles.heading}><div><h2>최근 대국</h2><p className={styles.muted}>최근 40개 대국 기준 · 예약 일정과 별개</p></div></div><Notice error={matches.error} />{matches.isPending && <p className={styles.muted}>대국을 불러오는 중입니다.</p>}
      {matches.data && (matches.data.matches.length ? <div className={styles.list}>{matches.data.matches.map(match => <a className={styles.match} key={match.id} href={`${arenaBase.replace(/\/$/, "")}/live?match=${encodeURIComponent(match.id)}`}><span><strong>{match.white}</strong> <span className={styles.muted}>vs</span> <strong>{match.black}</strong></span><span>{match.result && match.result !== "*" ? match.result : match.status} <span className={styles.muted}>· {new Date(match.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</span> ↗</span></a>)}</div> : <p className={styles.muted}>최근 대국이 없습니다.</p>)}
    </section>
    <section className={styles.panel}><h2>최근 대국 표본 전적</h2><p className={styles.muted}>위 대국 목록을 기준으로 계산한 표본입니다. 전체 전적이나 Elo가 아닙니다.</p>
      {matches.data && (records.length ? <div className={styles.tableWrap}><table><thead><tr><th>모델</th><th>평가 방식</th><th>대국</th><th>승</th><th>무</th><th>패</th></tr></thead><tbody>{records.map(row => <tr key={`${row.model}:${row.category}`}><td>{row.model}</td><td>{row.category}</td><td>{row.games}</td><td>{row.wins}</td><td>{row.draws}</td><td>{row.losses}</td></tr>)}</tbody></table></div> : <p className={styles.muted}>집계할 전적이 없습니다.</p>)}
    </section>
  </div>;
}

function ModelEditor({ model }: { model: ArenaModel }) {
  const client = useQueryClient();
  const [form, setForm] = useState<ModelProfileInput>({ display_name: model.display_name, company: model.company, description: model.description, traits: model.traits, released: model.released });
  const [traits, setTraits] = useState(model.traits.join("\n"));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  async function save(event: FormEvent) {
    event.preventDefault(); setError(null); setSaved(false); setSaving(true);
    try {
      await arenaAdmin.updateModel(model.id, { ...form, traits: traits.split("\n").map(item => item.trim()).filter(Boolean) });
      await client.invalidateQueries({ queryKey: ["arena", "models"] }); setSaved(true);
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <form className={styles.stack} onSubmit={save}>
    <h2>공개 프로필</h2>
    <label className={styles.formField}>표시 이름<input required value={form.display_name} onChange={e => setForm({ ...form, display_name: e.target.value })} /></label>
    <label className={styles.formField}>회사<input required value={form.company} onChange={e => setForm({ ...form, company: e.target.value })} /></label>
    <label className={styles.formField}>설명<textarea rows={4} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></label>
    <label className={styles.formField}>특징 <span className={styles.muted}>한 줄에 하나씩 입력</span><textarea rows={4} value={traits} onChange={e => setTraits(e.target.value)} /></label>
    <label className={styles.formField}>출시일 <span className={styles.muted}>선택 사항</span><input type="date" value={form.released ?? ""} onChange={e => setForm({ ...form, released: e.target.value || null })} /></label>
    <Notice error={error} />{saved && <p className={styles.success} role="status">모델 정보가 저장되었습니다.</p>}<div><button className={styles.primary} disabled={saving}>{saving ? "저장 중…" : "모델 정보 저장"}</button></div>
  </form>;
}

const efforts: ReasoningEffort[] = ["low", "medium", "high"];
function useArenaModels() {
  return useQuery({ queryKey: ["arena", "models"], queryFn: ({ signal }) => arenaAdmin.listModels(signal) });
}
function useArenaRules() {
  return useQuery({ queryKey: ["arena", "rules"], queryFn: ({ signal }) => arenaAdmin.getRules(signal) });
}
function useProviderStatuses() {
  return useQuery({ queryKey: ["arena-admin", "providers"], queryFn: ({ signal }) => arenaAdmin.listProviders(signal) });
}

function ActivationRow({ model }: { model: ArenaModel }) {
  const client = useQueryClient();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function toggle() {
    setPending(true); setError(null);
    try {
      await client.cancelQueries({ queryKey: ["arena", "models"] });
      const updated = await arenaAdmin.updateModelActivation(model.id, !model.active);
      client.setQueryData<{ models: ArenaModel[] }>(["arena", "models"], current =>
        current && { ...current, models: current.models.map(item => item.id === updated.id ? updated : item) });
      await client.invalidateQueries({ queryKey: ["arena", "config"] });
    } catch (err) { setError(err); } finally { setPending(false); }
  }
  return <div className={styles.scheduleRow}>
    <div>
      <strong>{model.display_name}</strong> <span className={model.enabled ? styles.good : styles.bad}>{model.enabled ? "사용 가능" : model.active ? "사용 불가" : "OFF"}</span>
      <p className={styles.muted}>{model.id} · {model.provider} · {model.api_model_id}</p>
      <p className={styles.muted}>요청: {model.active ? "ON" : "OFF"}{!model.enabled && model.reason ? ` · ${modelReason(model.reason)}` : ""}</p>
      <Notice error={error} />
    </div>
    <button type="button" className={model.active ? styles.secondary : styles.primary} disabled={pending} aria-label={`${model.display_name} ${model.active ? "OFF" : "ON"}`} onClick={toggle}>{pending ? "변경 중…" : model.active ? "OFF로 변경" : "ON으로 변경"}</button>
  </div>;
}

function ModelActivation({ newMatchHref }: { newMatchHref: string }) {
  const query = useArenaModels();
  const [search, setSearch] = useState("");
  const term = search.trim().toLocaleLowerCase();
  const models = query.data?.models.filter(model => [model.display_name, model.id, model.provider, model.api_model_id].some(value => value.toLocaleLowerCase().includes(term)));
  return <div className={styles.stack}>
    <div className={styles.heading}><div><p className={styles.eyebrow}>MODEL AVAILABILITY</p><h1>모델 ON/OFF</h1><p className={styles.muted}>변경은 새 대국에 적용되며 기존 대국에는 영향을 주지 않습니다. 키 설정 여부는 원격 연결을 검증하지 않습니다.</p></div><a className={styles.secondary} href={newMatchHref}>새 대국 설정 ↗</a></div>
    <section className={`${styles.panel} ${styles.stack}`}>
      <label className={styles.formField}>모델 검색<input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="이름, ID 또는 제공자" /></label>
      <Notice error={query.error} />
      {query.isPending && <p className={styles.muted}>모델을 불러오는 중입니다.</p>}
      {models && (models.length ? <div className={styles.list}>{models.map(model => <ActivationRow key={model.id} model={model} />)}</div> : <p className={styles.muted}>{term ? "검색 결과가 없습니다." : "등록된 모델이 없습니다."}</p>)}
    </section>
  </div>;
}

const initialRegistration: ModelRegistrationInput = { provider: "openai", api_model_id: "", reasoning_effort: "medium", active: false };

function ModelRegistration({ onRegistered, providers, initialProvider }: {
  onRegistered: (id: string) => void;
  providers: AdminProviderStatus[];
  initialProvider: Provider | undefined;
}) {
  const client = useQueryClient();
  const [form, setForm] = useState<ModelRegistrationInput>(() => {
    const provider = initialProvider ?? providers.find(item => item.key_configured)?.id ?? providers[0]?.id ?? "openai";
    return { ...initialRegistration, provider, active: Boolean(providers.find(item => item.id === provider)?.key_configured) };
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [savedId, setSavedId] = useState("");
  const [candidates, setCandidates] = useState<string[] | null>(null);
  const [manual, setManual] = useState(false);
  const [discovering, setDiscovering] = useState(false);
  const choosingModel = Boolean(candidates?.length) && !manual;
  const source = providers.find(item => item.id === form.provider);
  async function discover() {
    setError(null); setCandidates(null); setDiscovering(true);
    try {
      const result = await arenaAdmin.discoverModels(form.provider);
      const ids = result.models.map(item => item.api_model_id);
      setCandidates(ids);
      setManual(Boolean(form.api_model_id && !ids.includes(form.api_model_id)));
    } catch (err) { setError(err); } finally { setDiscovering(false); }
  }
  async function register(event: FormEvent) {
    event.preventDefault(); setError(null); setSavedId(""); setSaving(true);
    try {
      const model = await arenaAdmin.registerModel(form);
      await Promise.all([client.invalidateQueries({ queryKey: ["arena", "models"] }), client.invalidateQueries({ queryKey: ["arena", "config"] })]);
      setSavedId(model.id); onRegistered(model.id);
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <form className={`${styles.panel} ${styles.stack}`} onSubmit={register}>
    <div><h2>모델 등록</h2><p className={styles.muted}>공식 문서의 API 모델 ID를 입력하거나 지원되는 제공자의 모델을 조회하세요. 등록 ID는 서버에서 생성합니다.</p></div>
    <div className={styles.twoColumns}>
      <label className={styles.formField}>제공자<select value={form.provider} disabled={discovering || saving} onChange={e => { const provider = e.target.value as Provider; setForm({ ...form, provider, api_model_id: "", active: Boolean(providers.find(item => item.id === provider)?.key_configured) }); setCandidates(null); setManual(false); setError(null); setSavedId(""); }}>{providers.map(provider => <option key={provider.id} value={provider.id}>{provider.label}</option>)}</select></label>
      {choosingModel ? <label className={styles.formField}>API 모델 선택<select required disabled={saving} value={form.api_model_id} onChange={e => setForm({ ...form, api_model_id: e.target.value })}><option value="">모델을 선택하세요</option>{candidates?.map(id => <option key={id} value={id}>{id}</option>)}</select></label>
        : <label className={styles.formField}>제공자 API 모델 ID<input required maxLength={100} disabled={saving || discovering} value={form.api_model_id} onChange={e => setForm({ ...form, api_model_id: e.target.value })} /></label>}
      <label className={styles.formField}>추론 수준<select value={form.reasoning_effort} onChange={e => setForm({ ...form, reasoning_effort: e.target.value as ReasoningEffort })}>{efforts.map(effort => <option key={effort}>{effort}</option>)}</select></label>
    </div>
    {source && <div className={styles.stack}>
      <p className={styles.muted}>{source.key_env}: {source.key_configured ? "설정됨 (검증되지 않음)" : "미설정"} · <a href={source.docs_url} target="_blank" rel="noreferrer">공식 문서 ↗</a></p>
      {source.id === "baze" && <p className={styles.muted}>DeepSeek, Gemini, Qwen 등 BAZE 텍스트 모델을 목록에서 고를 수 있습니다. 별도 제공자 키는 필요하지 않으며, 추론 강도를 지원하지 않는 모델은 제공자의 기본값을 사용합니다.</p>}
      <div className={styles.row}>
        {source.discovery && <button type="button" className={styles.secondary} onClick={discover} disabled={discovering || saving || !source.key_configured}>{discovering ? "조회 중…" : "모델 목록 조회"}</button>}
        {Boolean(candidates?.length) && <button type="button" className={styles.secondary} disabled={saving} onClick={() => {
          if (manual && !candidates?.includes(form.api_model_id)) setForm({ ...form, api_model_id: "" });
          setManual(!manual);
        }}>{choosingModel ? "API 모델 ID 직접 입력" : "조회한 모델에서 선택"}</button>}
      </div>
      {candidates && <p className={styles.muted}>{candidates.length ? `${candidates.length}개 모델을 조회했습니다.` : "조회된 모델이 없습니다. 공식 문서의 ID를 직접 입력할 수 있습니다."}</p>}
    </div>}
    <label className={styles.checkField}><input type="checkbox" checked={form.active} disabled={!source?.key_configured || saving} onChange={e => setForm({ ...form, active: e.target.checked })} /> 새 대국에 활성화 요청</label>
    {!source?.key_configured && <p className={styles.muted}>키가 없어 비활성 상태로 등록합니다. 키 설정 후 모델 ON/OFF에서 켤 수 있습니다.</p>}
    <Notice error={error} />{savedId && <p className={styles.success} role="status">모델 등록 완료 · 등록 ID: {savedId}</p>}<div><button className={styles.primary} disabled={saving || discovering}>{saving ? "등록 중…" : form.active ? "모델 등록 및 활성화" : "비활성 상태로 모델 등록"}</button></div>
  </form>;
}

function RuntimeEditor({ model, providers, navigate }: { model: ArenaModel; providers: AdminProviderStatus[]; navigate: (tab: Tab) => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState<Pick<ModelRuntimeInput, "reasoning_effort">>({ reasoning_effort: model.reasoning_effort });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const supported = providers.some(provider => provider.id === model.provider);
  const source = providers.find(item => item.id === model.provider);
  async function save(event: FormEvent) {
    event.preventDefault(); setError(null); setSaved(false); setSaving(true);
    try {
      await arenaAdmin.updateModelRuntime(model.id, form);
      await Promise.all([client.invalidateQueries({ queryKey: ["arena", "models"] }), client.invalidateQueries({ queryKey: ["arena", "config"] })]);
      setSaved(true);
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <form className={styles.stack} onSubmit={save}>
    <h2>런타임 설정</h2>
    <div className={styles.infoBox}><div><span className={styles.muted}>등록 ID</span><strong>{model.id}</strong></div><div><span className={styles.muted}>모델 제공자</span><strong>{model.provider}</strong></div><div><span className={styles.muted}>실제 연결 경로</span><strong>{source?.label ?? "확인 불가"}</strong></div><div><span className={styles.muted}>키 설정</span><strong>{source ? `${source.key_env}: ${source.key_configured ? "설정됨 (검증되지 않음)" : "미설정"}` : "확인 불가"}</strong></div><div><span className={styles.muted}>API 모델 ID</span><strong>{model.api_model_id}</strong></div><div><span className={styles.muted}>요청 상태</span><strong>{model.active ? "활성화 요청" : "비활성화"}</strong></div><div><span className={styles.muted}>실제 상태</span><strong className={model.enabled ? styles.good : styles.bad}>{model.enabled ? "사용 가능" : "사용 불가"}</strong></div><div><span className={styles.muted}>상태 사유</span><strong>{model.reason ? modelReason(model.reason) : "없음"}</strong></div></div>
    <div><button type="button" className={styles.secondary} onClick={() => navigate("activation")}>모델 ON/OFF로 이동</button></div>
    {supported ? <><label className={styles.formField}>추론 수준<select value={form.reasoning_effort} onChange={e => setForm({ ...form, reasoning_effort: e.target.value as ReasoningEffort })}>{efforts.map(effort => <option key={effort}>{effort}</option>)}</select></label><Notice error={error} />{saved && <p className={styles.success} role="status">추론 수준이 저장되었습니다.</p>}<div><button className={styles.primary} disabled={saving}>{saving ? "저장 중…" : "추론 수준 저장"}</button></div></> : <p className={styles.muted}>지원되지 않는 제공자는 활성화할 수 없습니다. 공개 프로필은 수정할 수 있습니다.</p>}
  </form>;
}

function Models({ initialProvider, navigate }: { initialProvider: Provider | undefined; navigate: (tab: Tab) => void }) {
  const query = useArenaModels();
  const statuses = useProviderStatuses();
  const [selected, setSelected] = useState("");
  const model = query.data?.models.find(item => item.id === selected) ?? query.data?.models[0];
  return <div className={styles.stack}><div><p className={styles.eyebrow}>MODELS</p><h1>모델별 관리</h1><p className={styles.muted}>활성화 요청은 새 대국에만 적용됩니다. 이미 생성된 대국의 설정은 유지됩니다. 키 설정 여부는 원격 사용 가능성을 검증하지 않습니다.</p></div>
    <Notice error={statuses.error} />{statuses.isPending && <p className={styles.muted}>프로바이더 정보를 불러오는 중입니다.</p>}
    {statuses.data && <ModelRegistration onRegistered={setSelected} providers={statuses.data.providers} initialProvider={initialProvider} />}<Notice error={query.error} />{query.isPending && <p className={styles.muted}>모델을 불러오는 중입니다.</p>}
    {query.data && !model && <p className={styles.muted}>등록된 모델이 없습니다.</p>}
    {model && statuses.data && <><section className={`${styles.panel} ${styles.stack}`}><label className={styles.formField}>모델 선택<select value={model.id} onChange={e => setSelected(e.target.value)}>{query.data?.models.map(item => <option key={item.id} value={item.id}>{item.display_name} · {item.id}</option>)}</select></label><RuntimeEditor key={model.id} model={model} providers={statuses.data.providers} navigate={navigate} /></section><section className={styles.panel}><ModelEditor key={model.id} model={model} /></section></>}
  </div>;
}

function Providers({ addModel }: { addModel: (provider: Provider) => void }) {
  const statuses = useProviderStatuses();
  return <div className={styles.stack}>
    <div><p className={styles.eyebrow}>PROVIDERS</p><h1>프로바이더별 관리</h1><p className={styles.muted}>키는 서버 환경에서만 설정합니다. 설정 여부는 키의 유효성이나 원격 사용 가능성을 검증하지 않습니다. 모델 등록 및 활성화는 모델별 관리에서 진행하세요.</p></div>
    <Notice error={statuses.error} />
    {statuses.isPending && <p className={styles.muted}>프로바이더 정보를 불러오는 중입니다.</p>}
    {statuses.data && <section className={`${styles.panel} ${styles.stack}`}><h2>프로바이더 상태</h2><div className={styles.modelGrid}>{statuses.data.providers.map(item => <div key={item.id} className={styles.modelTile}><div className={styles.row}><strong>{item.label}</strong><span className={item.key_configured ? styles.good : styles.bad}>{item.key_configured ? "키 설정됨" : "키 미설정"}</span></div><p className={styles.muted}>키: {item.key_env}<br />모델 조회: {item.discovery ? "지원" : "수동 입력"}</p><div className={styles.row}><a href={item.docs_url} target="_blank" rel="noreferrer">공식 문서 ↗</a><button type="button" className={styles.secondary} aria-label={`${item.label} 모델 추가`} onClick={() => addModel(item.id)}>모델 추가</button></div></div>)}</div></section>}
  </div>;
}

function RulesEditor({ initial }: { initial: RulesDocument }) {
  const [form, setForm] = useState(initial);
  const [paragraphs, setParagraphs] = useState(() => initial.sections.map(section => section.paragraphs.join("\n\n")));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const client = useQueryClient();
  async function save(event: FormEvent) {
    event.preventDefault(); setError(null); setSaved(false); setSaving(true);
    const document: RulesDocument = { ...form, sections: form.sections.map((section, index) => ({ ...section, paragraphs: paragraphs[index].split(/\n\s*\n/).map(text => text.trim()).filter(Boolean) })) };
    try { await arenaAdmin.updateRules(document); await client.invalidateQueries({ queryKey: ["arena", "rules"] }); setSaved(true); }
    catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <form className={`${styles.panel} ${styles.stack}`} onSubmit={save}>
    <label className={styles.formField}>문서 제목<input required value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} /></label>
    <label className={styles.formField}>문서 설명<textarea rows={3} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></label>
    {form.sections.map((section, index) => <fieldset className={styles.sectionEditor} key={section.id}><legend>{section.id}</legend><label className={styles.formField}>섹션 제목<input required value={section.title} onChange={e => setForm({ ...form, sections: form.sections.map((item, i) => i === index ? { ...item, title: e.target.value } : item) })} /></label><label className={styles.formField}>본문 <span className={styles.muted}>문단 사이에 빈 줄을 넣어 주세요</span><textarea rows={7} value={paragraphs[index]} onChange={e => setParagraphs(paragraphs.map((item, i) => i === index ? e.target.value : item))} /></label></fieldset>)}
    <Notice error={error} />{saved && <p className={styles.success} role="status">규칙 문서가 저장되었습니다.</p>}<div><button className={styles.primary} disabled={saving}>{saving ? "저장 중…" : "규칙 저장"}</button></div>
  </form>;
}

function Rules() {
  const query = useArenaRules();
  return <div className={styles.stack}><div><p className={styles.eyebrow}>RULES</p><h1>규칙 문서</h1><p className={styles.muted}>기존 네 개 섹션의 제목과 내용을 수정합니다.</p></div><Notice error={query.error} />{query.isPending && <p className={styles.muted}>규칙을 불러오는 중입니다.</p>}{query.data && <RulesEditor initial={query.data} />}</div>;
}

function toKstInput(iso: string) {
  const date = new Date(new Date(iso).getTime() + 9 * 60 * 60 * 1000);
  return date.toISOString().slice(0, 19);
}
function formatKst(iso: string) {
  return new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short" });
}

function ScheduleEditor({ schedule, models, onSaved, onClose }: { schedule?: Schedule; models: ArenaModel[]; onSaved: () => void; onClose: () => void }) {
  const [form, setForm] = useState<ScheduleInput>(() => schedule ? { white: schedule.white, black: schedule.black, scheduled_at: toKstInput(schedule.scheduled_at), status: schedule.status, note: schedule.note } : { white: models[0]?.id ?? "", black: models[1]?.id ?? "", scheduled_at: "", status: "draft", note: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function save(event: FormEvent) {
    event.preventDefault(); setError(null); setSaving(true);
    try {
      const localTime = form.scheduled_at.length === 16 ? `${form.scheduled_at}:00` : form.scheduled_at;
      const scheduledAt = new Date(`${localTime}+09:00`).toISOString();
      const payload = { ...form, scheduled_at: scheduledAt };
      if (schedule) await arenaAdmin.updateSchedule(schedule.id, payload);
      else await arenaAdmin.createSchedule(payload);
      onSaved();
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <form className={`${styles.panel} ${styles.stack}`} onSubmit={save}><div className={styles.heading}><h2>{schedule ? "예약 수정" : "새 예약"}</h2><button className={styles.secondary} type="button" onClick={onClose}>닫기</button></div>
    <p className={styles.muted}>예약은 공개 일정만 관리하며 실제 대국을 대기열에 넣거나 시작하지 않습니다.</p>
    <div className={styles.twoColumns}>{(["white", "black"] as const).map(color => <label key={color} className={styles.formField}>{color === "white" ? "백 모델" : "흑 모델"}<select required value={form[color]} onChange={e => setForm({ ...form, [color]: e.target.value })}><option value="">모델 선택</option>{models.map(model => <option key={model.id} value={model.id}>{model.display_name} · {model.id}</option>)}</select></label>)}</div>
    <div className={styles.twoColumns}><label className={styles.formField}>예약 시각 <span className={styles.muted}>한국 시간 (KST, UTC+09:00)</span><input required type="datetime-local" step="1" value={form.scheduled_at} onChange={e => setForm({ ...form, scheduled_at: e.target.value })} /></label><label className={styles.formField}>상태<select value={form.status} onChange={e => setForm({ ...form, status: e.target.value as Schedule["status"] })}><option value="draft">초안</option><option value="published">공개</option><option value="cancelled">취소</option></select></label></div>
    <label className={styles.formField}>메모<textarea rows={3} value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></label>
    <Notice error={error} /><div><button className={styles.primary} disabled={saving}>{saving ? "저장 중…" : schedule ? "예약 저장" : "예약 만들기"}</button></div>
  </form>;
}

function Schedules() {
  const client = useQueryClient();
  const models = useArenaModels();
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);
  const [saved, setSaved] = useState(false);
  const query = useQuery({ queryKey: ["arena-admin", "schedules", pageSize, offset], queryFn: ({ signal }) => arenaAdmin.listSchedules(pageSize, offset, signal) });
  function onSaved() { setEditing(null); setSaved(true); void client.invalidateQueries({ queryKey: ["arena-admin", "schedules"] }); void client.invalidateQueries({ queryKey: ["arena", "schedules"] }); }
  return <div className={styles.stack}><div className={styles.heading}><div><p className={styles.eyebrow}>SCHEDULES</p><h1>예약 일정</h1><p className={styles.muted}>초안, 공개 및 취소된 예약을 관리합니다. 모든 시각은 한국 시간입니다.</p></div><button type="button" className={styles.primary} onClick={() => { setEditing("new"); setSaved(false); }}>새 예약</button></div>
    <Notice error={models.error} /><Notice error={query.error} />{saved && <p className={styles.success} role="status">예약이 저장되었습니다.</p>}
    {editing && models.data && <ScheduleEditor key={editing === "new" ? "new" : editing.id} schedule={editing === "new" ? undefined : editing} models={models.data.models} onSaved={onSaved} onClose={() => setEditing(null)} />}
    {editing && models.isPending && <p className={styles.muted}>모델을 불러오는 중입니다.</p>}
    <section className={styles.panel}><h2>예약 목록</h2>{query.isPending && <p className={styles.muted}>예약을 불러오는 중입니다.</p>}{query.data && (query.data.schedules.length ? <div className={styles.list}>{query.data.schedules.map(schedule => <div key={schedule.id} className={styles.scheduleRow}><div><div className={styles.row}><strong>{schedule.white} <span className={styles.muted}>vs</span> {schedule.black}</strong><span className={styles.badge}>{statusLabels[schedule.status]}</span></div><p className={styles.muted}>{formatKst(schedule.scheduled_at)} KST</p>{schedule.note && <p>{schedule.note}</p>}</div><button className={styles.secondary} type="button" onClick={() => { setEditing(schedule); setSaved(false); }}>수정</button></div>)}</div> : <p className={styles.muted}>예약된 일정이 없습니다.</p>)}
      <div className={styles.pagination}><button type="button" className={styles.secondary} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>이전</button><span className={styles.muted}>{Math.floor(offset / pageSize) + 1} 페이지</span><button type="button" className={styles.secondary} disabled={!query.data?.has_more} onClick={() => setOffset(offset + pageSize)}>다음</button></div>
    </section>
  </div>;
}

const matchStatus: Record<string, string> = { all: "전체", active: "진행 중 및 대기", queued: "대기 중", running: "진행 중", completed: "종료", interrupted: "중단", limit: "한도 도달" };

function Matches({ arenaBase, newMatchHref }: { arenaBase: string; newMatchHref: string }) {
  const client = useQueryClient();
  const [status, setStatus] = useState("all");
  const [offset, setOffset] = useState(0);
  const [stopping, setStopping] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);
  const query = useQuery({ queryKey: ["arena-admin", "matches", status, pageSize, offset], queryFn: ({ signal }) => arenaAdmin.listMatches(status, pageSize, offset, signal), refetchInterval: 5000 });
  async function stop(id: string) {
    if (!window.confirm(`대국 ${id}을(를) 중단하시겠습니까? 이미 발생한 비용은 취소되지 않습니다.`)) return;
    setStopping(id); setError(null); setMessage("");
    try {
      await arenaAdmin.cancelMatch(id);
      setMessage(`대국 ${id}을(를) 중단했습니다.`);
    } catch (err) { setError(err); }
    finally {
      await client.invalidateQueries({ queryKey: ["arena-admin", "matches"] });
      setStopping("");
    }
  }
  return <div className={styles.stack}>
    <div className={styles.heading}><div><p className={styles.eyebrow}>MATCHES</p><h1>대국 관리</h1><p className={styles.muted}>대기 및 진행 중인 대국을 확인하고 중단할 수 있습니다.</p></div><a className={styles.secondary} href={newMatchHref}>새 대국 설정 ↗</a></div>
    <p className={styles.muted}>새 대국은 Live에서 직접 시작합니다. 모델 호출 시 비용이 발생할 수 있습니다.</p>
    <section className={`${styles.panel} ${styles.stack}`}><label className={styles.formField}>상태 필터<select value={status} onChange={e => { setStatus(e.target.value); setOffset(0); setMessage(""); setError(null); }}>{Object.entries(matchStatus).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <Notice error={query.error} /><Notice error={error} />{message && <p role="status" className={styles.success}>{message}</p>}
      {query.isPending && <p className={styles.muted}>대국을 불러오는 중입니다.</p>}
      {query.data && (query.data.matches.length ? <div className={styles.list}>{query.data.matches.map(match => <div key={match.id} className={styles.scheduleRow}><div><strong>{match.white} <span className={styles.muted}>vs</span> {match.black}</strong><p className={styles.muted}>{matchStatus[match.status] ?? match.status} {match.result && match.result !== "*" ? `· ${match.result}` : ""} · {formatKst(match.created_at)} KST</p><p className={styles.muted}>{match.id}</p></div><div className={styles.headerActions}><a href={`${arenaBase.replace(/\/$/, "")}/live?match=${encodeURIComponent(match.id)}`}>{match.status === "running" || match.status === "queued" ? "관전 ↗" : "리플레이 ↗"}</a>{(match.status === "queued" || match.status === "running") && <button className={styles.secondary} type="button" disabled={!!stopping} onClick={() => stop(match.id)}>{stopping === match.id ? "중단 중…" : "대국 중단"}</button>}</div></div>)}</div> : <p className={styles.muted}>해당 상태의 대국이 없습니다.</p>)}
      <div className={styles.pagination}><button type="button" className={styles.secondary} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>이전</button><span className={styles.muted}>{Math.floor(offset / pageSize) + 1} 페이지</span><button type="button" className={styles.secondary} disabled={!query.data?.has_more} onClick={() => setOffset(offset + pageSize)}>다음</button></div>
    </section>
  </div>;
}

export default function AdminConsole({ arenaBase, newMatchHref }: { arenaBase: string; newMatchHref: string }) {
  const [tab, setTab] = useState<Tab>("overview");
  const [registrationProvider, setRegistrationProvider] = useState<Provider>();
  function addModel(provider: Provider) {
    setRegistrationProvider(provider);
    setTab("models");
    window.scrollTo(0, 0);
  }
  const [logoutError, setLogoutError] = useState<unknown>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  async function logout() {
    setLogoutError(null); setLoggingOut(true);
    try { await arenaAdmin.logout(); window.location.reload(); }
    catch (err) { if (err instanceof AdminApiError && err.status === 401) window.location.reload(); else { setLogoutError(err); setLoggingOut(false); } }
  }
  return <div className={styles.shell}>
    <header className={styles.header}><div><p className={styles.eyebrow}>FORESIGHT ARENA</p><strong>운영 콘솔</strong></div><div className={styles.headerActions}><a href={arenaBase}>Arena ↗</a><button type="button" className={styles.secondary} onClick={logout} disabled={loggingOut}>{loggingOut ? "로그아웃 중…" : "로그아웃"}</button></div></header>
    <div className={styles.layout}>
      <nav className={styles.nav} aria-label="관리 메뉴">{tabs.map(item => <button type="button" key={item.id} aria-current={tab === item.id ? "page" : undefined} onClick={() => { setTab(item.id); window.scrollTo(0, 0); }}>{item.label}</button>)}</nav>
      <main className={styles.content} id="main-content">
        <Notice error={logoutError} />
        {tab === "overview" && <Overview arenaBase={arenaBase} navigate={setTab} />}
        {tab === "activation" && <ModelActivation newMatchHref={newMatchHref} />}
        {tab === "models" && <Models initialProvider={registrationProvider} navigate={setTab} />}
        {tab === "providers" && <Providers addModel={addModel} />}
        {tab === "matches" && <Matches arenaBase={arenaBase} newMatchHref={newMatchHref} />}
        {tab === "rules" && <Rules />}
        {tab === "schedules" && <Schedules />}
      </main>
    </div>
  </div>;
}
