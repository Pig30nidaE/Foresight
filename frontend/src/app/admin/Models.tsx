import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Plus, Search } from "lucide-react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelReason } from "@/features/arena/data/format";
import type { ArenaModel, ModelProfileInput, ModelRegistrationInput, Provider, ReasoningEffort } from "@/features/arena/data/types";
import { arenaAdmin, type AdminProviderStatus } from "@/features/arena/admin/client";
import { ExternalLink, ModelStatus, Notice, PageHeading, ReadState, RefreshButton, Sheet, Status, modelsKey, useModels, useProviders, type ModelFilter } from "./console-shared";
import styles from "./admin.module.css";

const modelFilters: Record<ModelFilter, string> = { all: "전체", enabled: "사용 가능", blocked: "사용 불가", inactive: "꺼짐" };
const efforts: Record<ReasoningEffort, string> = { low: "낮음", medium: "보통", high: "높음" };
const effortOptions = Object.entries(efforts).map(([value, label]) => <option key={value} value={value}>{label}</option>);
const emptyProviders: AdminProviderStatus[] = [];

function useUpdateModelCache() {
  const client = useQueryClient();
  return async (model: ArenaModel) => {
    await client.cancelQueries({ queryKey: modelsKey });
    client.setQueryData<{ models: ArenaModel[] }>(modelsKey, current => {
      if (!current) return;
      const exists = current.models.some(item => item.id === model.id);
      return { models: exists ? current.models.map(item => item.id === model.id ? model : item) : [...current.models, model] };
    });
    void client.invalidateQueries({ queryKey: modelsKey });
    void client.invalidateQueries({ queryKey: ["arena", "models"] });
    void client.invalidateQueries({ queryKey: ["arena", "config"] });
  };
}

function ModelDetails({ model, provider, current, onClose }: { model: ArenaModel; provider?: AdminProviderStatus; current: boolean; onClose: () => void }) {
  const updateCache = useUpdateModelCache();
  const [mode, setMode] = useState<"detail" | "profile" | "runtime">("detail");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState("");
  const [baseline, setBaseline] = useState<ModelProfileInput>(model);
  const [profile, setProfile] = useState<ModelProfileInput>(model);
  const [traits, setTraits] = useState(model.traits.join("\n"));
  const [effort, setEffort] = useState(model.reasoning_effort);
  const profileDirty = profile.display_name !== baseline.display_name || profile.company !== baseline.company || profile.description !== baseline.description || profile.released !== baseline.released || traits !== baseline.traits.join("\n");
  const dirty = mode === "profile" ? profileDirty : mode === "runtime" && effort !== model.reasoning_effort;
  function show(next: typeof mode) {
    setMode(next); setMessage(""); setError(null);
    if (next === "profile") {
      const data: ModelProfileInput = { display_name: model.display_name, company: model.company, description: model.description, released: model.released, traits: model.traits };
      setProfile(data); setBaseline(data); setTraits(data.traits.join("\n"));
    } else if (next === "runtime") setEffort(model.reasoning_effort);
  }
  async function mutate(request: () => Promise<ArenaModel>, success: string) {
    setPending(true); setError(null); setMessage("");
    try {
      await updateCache(await request());
      setMode("detail"); setMessage(success);
    } catch (err) { setError(err); } finally { setPending(false); }
  }
  function toggleActivation() {
    const enable = !model.active;
    if (!current || pending || (enable && !provider?.key_configured)) return;
    if (!window.confirm(`${model.display_name} 모델을 ${enable ? "활성화" : "비활성화"}할까요? 새 대국에만 적용됩니다.`)) return;
    void mutate(() => arenaAdmin.updateModelActivation(model.id, enable), enable ? "활성화 상태를 변경했습니다." : "모델을 비활성화했습니다.");
  }
  function saveProfile(event: FormEvent) {
    event.preventDefault();
    if (!dirty || pending || !current) return;
    void mutate(() => arenaAdmin.updateModel(model.id, { ...profile, traits: traits.split("\n").map(item => item.trim()).filter(Boolean) }), "공개 프로필을 저장했습니다.");
  }
  function saveRuntime(event: FormEvent) {
    event.preventDefault();
    if (!dirty || pending || !current || !provider) return;
    if (!window.confirm("새 대국의 추론 수준을 변경할까요? 응답 시간과 비용이 달라질 수 있습니다.")) return;
    void mutate(() => arenaAdmin.updateModelRuntime(model.id, { reasoning_effort: effort }), "추론 수준을 변경했습니다.");
  }
  return <Sheet title={mode === "profile" ? "공개 프로필" : mode === "runtime" ? "런타임 설정" : model.display_name} subtitle={mode !== "detail" || model.display_name !== model.id ? <code>{model.id}</code> : undefined} busy={pending} dirty={dirty} onClose={onClose}>
    <Notice error={error} />{message && <p role="status" className={styles.success}>{message}</p>}
    {mode !== "detail" && <button type="button" className={styles.textButton} disabled={pending} onClick={() => {
      if (!dirty || window.confirm("저장하지 않은 변경을 버릴까요?")) show("detail");
    }}><ArrowLeft size={15} aria-hidden="true" />모델 상세</button>}
    {mode === "detail" && <>
      <div className={styles.detailLead}><ModelIcon model={model.id} size={30} /><ModelStatus model={model} /></div>
      <dl className={styles.detailList}>
        <div><dt>API 모델 ID</dt><dd><code>{model.api_model_id}</code></dd></div>
        <div><dt>제공자</dt><dd>{provider?.label ?? model.provider}</dd></div>
        <div><dt>서버 설정</dt><dd>{provider ? <>{provider.key_configured ? "설정됨" : "미설정"} · <code>{provider.key_env}</code></> : "확인할 수 없음"}</dd></div>
        <div><dt>활성화 요청</dt><dd>{model.active ? "켜짐" : "꺼짐"}</dd></div>
        {model.active && !model.enabled && <div><dt>사용 불가 사유</dt><dd>{modelReason(model.reason)}</dd></div>}
        <div><dt>추론 수준</dt><dd>{efforts[model.reasoning_effort]}</dd></div>
      </dl>
      <p className={styles.muted}>활성화·추론 변경은 새 대국에만 적용됩니다.</p>
      <div className={styles.actions}>
        <button type="button" className={styles.secondary} disabled={!current || pending || (!model.active && !provider?.key_configured)} onClick={toggleActivation}>{pending ? "변경 중…" : model.active ? "비활성화" : "활성화"}</button>
        {provider && <button type="button" className={styles.secondary} disabled={!current || pending} onClick={() => show("runtime")}>추론 수준 수정</button>}
        <button type="button" className={styles.secondary} disabled={!current || pending} onClick={() => show("profile")}>프로필 수정</button>
      </div>
      <section className={styles.formSection}>
        <h3>공개 프로필</h3>
        <p>{model.company}{model.released ? ` · ${model.released} 출시` : ""}</p>
        {model.description && <p className={styles.multiline}>{model.description}</p>}
        {model.traits.length > 0 && <ul className={styles.traits}>{model.traits.map((trait, index) => <li key={index}>{trait}</li>)}</ul>}
      </section>
    </>}
    {mode === "runtime" && <form onSubmit={saveRuntime}>
      <fieldset className={styles.fields} disabled={pending}>
        <label className={styles.formField}>추론 수준<select value={effort} onChange={event => setEffort(event.target.value as ReasoningEffort)}>{effortOptions}</select></label>
        <p className={styles.muted}>추론 수준을 지원하지 않는 모델은 제공자의 기본값을 사용합니다.</p>
        <div><button className={styles.primary} type="submit" disabled={!dirty || !current}>{pending ? "저장 중…" : "변경 저장"}</button></div>
      </fieldset>
    </form>}
    {mode === "profile" && <form onSubmit={saveProfile}>
      <fieldset className={styles.fields} disabled={pending}>
        <div className={styles.twoColumns}>
          <label className={styles.formField}>표시 이름<input required maxLength={200} value={profile.display_name} onChange={event => setProfile({ ...profile, display_name: event.target.value })} /></label>
          <label className={styles.formField}>회사<input required maxLength={200} value={profile.company} onChange={event => setProfile({ ...profile, company: event.target.value })} /></label>
        </div>
        <label className={styles.formField}>설명<textarea rows={5} maxLength={5000} value={profile.description} onChange={event => setProfile({ ...profile, description: event.target.value })} /></label>
        <label className={styles.formField}>특징 <span className={styles.muted}>한 줄에 하나씩</span><textarea rows={4} value={traits} onChange={event => setTraits(event.target.value)} /></label>
        <label className={styles.formField}>출시일<input type="date" value={profile.released ?? ""} onChange={event => setProfile({ ...profile, released: event.target.value || null })} /></label>
        <div><button className={styles.primary} type="submit" disabled={!dirty || !current}>{pending ? "저장 중…" : "프로필 저장"}</button></div>
      </fieldset>
    </form>}
  </Sheet>;
}

function Registration({ providers, initialProvider, onClose, onRegistered }: { providers: AdminProviderStatus[]; initialProvider?: Provider; onClose: () => void; onRegistered: (model: ArenaModel) => void }) {
  const updateCache = useUpdateModelCache();
  const [form, setForm] = useState<ModelRegistrationInput>(() => ({ provider: initialProvider ?? providers.find(provider => provider.key_configured)?.id ?? providers[0].id, api_model_id: "", reasoning_effort: "medium", active: false }));
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [discovering, setDiscovering] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [candidates, setCandidates] = useState<string[] | null>(null);
  const [manual, setManual] = useState(false);
  const provider = providers.find(item => item.id === form.provider);
  const choose = Boolean(candidates?.length) && !manual;
  const busy = saving || discovering;
  async function discover() {
    setError(null); setDiscovering(true);
    try {
      const result = await arenaAdmin.discoverModels(form.provider);
      const ids = result.models.map(item => item.api_model_id);
      setCandidates(ids);
      setManual(Boolean(form.api_model_id && !ids.includes(form.api_model_id)));
    } catch (err) { setError(err); } finally { setDiscovering(false); }
  }
  async function register(event: FormEvent) {
    event.preventDefault();
    if (busy || !provider || !form.api_model_id.trim()) return;
    const active = provider.key_configured && form.active;
    if (active && !window.confirm("등록과 함께 새 대국에서 사용할 수 있도록 활성화할까요?")) return;
    setError(null); setSaving(true);
    try {
      const model = await arenaAdmin.registerModel({ ...form, active, api_model_id: form.api_model_id.trim() });
      await updateCache(model);
      onRegistered(model);
    } catch (err) { setError(err); } finally { setSaving(false); }
  }
  return <Sheet title="모델 등록" busy={busy} dirty={dirty} onClose={onClose}>
    <form onSubmit={register} onChange={() => setDirty(true)}>
      <fieldset className={styles.fields} disabled={busy}>
        <label className={styles.formField}>제공자<select value={form.provider} onChange={event => {
          setForm({ ...form, provider: event.target.value as Provider, api_model_id: "", active: false }); setCandidates(null); setManual(false); setError(null);
        }}>{providers.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
        {provider && <div className={styles.actions}>
          <Status tone={provider.key_configured ? "good" : "neutral"}>{provider.key_configured ? "설정됨" : "미설정"}</Status>
          <ExternalLink href={provider.docs_url} newTab>공식 문서</ExternalLink>
        </div>}
        {provider?.id === "baze" && <p className={styles.muted}>BAZE 목록의 모델은 BAZE 키만 사용합니다.</p>}
        {provider?.id === "vertex" && <p className={styles.muted}>Gemini 모델은 서버에 <code>VERTEX_AI_API_KEY</code>와 <code>GOOGLE_CLOUD_PROJECT</code>를, Grok·Mistral 모델은 <code>VERTEX_PROJECT_ID</code>와 Google 로그인을 설정하세요. 모델 ID는 Vertex AI의 Gemini 텍스트 모델 문서에서 확인할 수 있습니다.</p>}
        {choose ? <label className={styles.formField}>API 모델<select required value={form.api_model_id} onChange={event => setForm({ ...form, api_model_id: event.target.value })}>
          <option value="">모델 선택</option>{candidates?.map(id => <option key={id} value={id}>{id}</option>)}
        </select></label> : <label className={styles.formField}>API 모델 ID<input required maxLength={100} value={form.api_model_id} onChange={event => setForm({ ...form, api_model_id: event.target.value })} /></label>}
        {provider?.discovery && <div className={styles.actions}>
          <button type="button" className={styles.secondary} onClick={() => void discover()} disabled={!provider.key_configured}>{discovering ? "조회 중…" : candidates ? "다시 조회" : "제공자 모델 조회"}</button>
          {!!candidates?.length && <button type="button" className={styles.textButton} onClick={() => {
            if (manual && !candidates.includes(form.api_model_id)) { setForm({ ...form, api_model_id: "" }); setDirty(true); }
            setManual(!manual);
          }}>{choose ? "직접 입력" : "조회 결과에서 선택"}</button>}
        </div>}
        {candidates && <p className={styles.muted} role="status">{candidates.length ? `${candidates.length}개 모델을 찾았습니다.` : "조회된 모델이 없습니다. API 모델 ID를 직접 입력할 수 있습니다."}</p>}
        <label className={styles.formField}>추론 수준<select value={form.reasoning_effort} onChange={event => setForm({ ...form, reasoning_effort: event.target.value as ReasoningEffort })}>{effortOptions}</select></label>
        <label className={styles.checkField}><input type="checkbox" checked={form.active && !!provider?.key_configured} disabled={!provider?.key_configured} onChange={event => setForm({ ...form, active: event.target.checked })} />등록 후 바로 활성화</label>
        {!provider?.key_configured && <p className={styles.muted}>필수 서버 설정이 없어 비활성 상태로 등록됩니다.</p>}
        <Notice error={error} />
        <div><button type="submit" className={styles.primary} disabled={!form.api_model_id.trim()}>{saving ? "등록 중…" : "등록"}</button></div>
      </fieldset>
    </form>
  </Sheet>;
}

export function Models({ initialFilter = "all", initialProvider, startRegistration = false }: { initialFilter?: ModelFilter; initialProvider?: Provider; startRegistration?: boolean }) {
  const query = useModels();
  const providers = useProviders();
  const sources = providers.data?.providers ?? emptyProviders;
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState(initialFilter);
  const [source, setSource] = useState<Provider | "">(startRegistration ? "" : initialProvider ?? "");
  const [registering, setRegistering] = useState(startRegistration);
  const [selected, setSelected] = useState("");
  const [registered, setRegistered] = useState("");
  const term = search.trim().toLowerCase();
  const models = query.data?.models;
  const visible = models?.filter(model => (!source || source === model.provider)
    && (filter === "all" || (filter === "enabled" && model.enabled) || (filter === "blocked" && model.active && !model.enabled) || (filter === "inactive" && !model.active))
    && (!term || [model.display_name, model.company, model.id, model.provider, model.api_model_id].some(value => value.toLowerCase().includes(term))));
  const model = models?.find(item => item.id === selected);
  return <div className={styles.workspace}>
    <PageHeading title="모델" action={<button type="button" className={styles.primary} disabled={!sources.length || providers.isError || !models || query.isError} onClick={() => { setRegistered(""); setRegistering(true); }}><Plus size={16} aria-hidden="true" />모델 등록</button>} />
    <ReadState query={providers} label="제공자" />
    <div className={styles.toolbar}>
      <label className={styles.search}><Search size={16} aria-hidden="true" /><input aria-label="모델 검색" type="search" placeholder="이름이나 모델 ID 검색" value={search} onChange={event => setSearch(event.target.value)} /></label>
      <select className={styles.select} aria-label="가용 상태" value={filter} onChange={event => setFilter(event.target.value as ModelFilter)}>{Object.entries(modelFilters).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      <select className={styles.select} aria-label="제공자 필터" value={source} onChange={event => setSource(event.target.value as Provider | "")}>
        <option value="">모든 제공자</option>{sources.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        {source && !sources.some(item => source === item.id) && <option value={source}>{source}</option>}
      </select>
      <RefreshButton busy={query.isFetching || providers.isFetching} onClick={() => { void query.refetch(); void providers.refetch(); }} />
    </div>
    <ReadState query={query} label="모델" />
    {registered && <p className={styles.success} role="status">{registered} 모델을 등록했습니다.</p>}
    {models && visible && <section aria-label="모델 목록">
      <div className={`${styles.listHead} ${styles.modelRow}`} aria-hidden="true"><span>모델 · {visible.length}개</span><span>제공자</span><span>가용 상태</span><span /></div>
      {visible.length ? <ul className={styles.list}>{visible.map(item => <li key={item.id} className={`${styles.dataRow} ${styles.modelRow}`}>
        <button type="button" className={styles.rowTitle} aria-label={`${item.display_name} 상세`} onClick={() => setSelected(item.id)}>
          <ModelIcon model={item.id} size={23} /><span><strong>{item.display_name}</strong>{item.display_name !== item.id && <code>{item.id}</code>}</span>
        </button>
        <span className={styles.providerColumn}>{sources.find(source => source.id === item.provider)?.label ?? item.provider}</span>
        <span><ModelStatus model={item} />{item.active && !item.enabled && <small className={styles.rowAside}>{modelReason(item.reason)}</small>}</span>
        <ArrowRight size={16} className={styles.rowArrow} aria-hidden="true" />
      </li>)}</ul> : <p className={styles.empty}>{term || source || filter !== "all" ? "조건에 맞는 모델이 없습니다." : "등록된 모델이 없습니다."}</p>}
    </section>}
    {registering && sources.length > 0 && models && <Registration providers={sources} initialProvider={source || initialProvider} onClose={() => setRegistering(false)} onRegistered={item => {
      setRegistering(false); setSelected(item.id); setRegistered(item.display_name);
      setSearch(""); setFilter("all"); setSource("");
    }} />}
    {model && <ModelDetails key={model.id} model={model} provider={providers.isError ? undefined : sources.find(item => item.id === model.provider)} current={!query.isError} onClose={() => setSelected("")} />}
  </div>;
}

export function Providers({ missingOnly = false, addModel, showModels }: { missingOnly?: boolean; addModel: (provider: Provider) => void; showModels: (provider: Provider) => void }) {
  const query = useProviders();
  const models = useModels();
  const [filter, setFilter] = useState(missingOnly ? "missing" : "all");
  const providers = query.data?.providers.filter(item => filter === "all" || !item.key_configured);
  return <div className={styles.workspace}>
    <PageHeading title="제공자" detail="필수 환경 변수는 서버에서 설정합니다. 키 유효성이나 연결 상태는 확인하지 않습니다." />
    <div className={styles.toolbar}>
      <select className={styles.select} aria-label="서버 설정 필터" value={filter} onChange={event => setFilter(event.target.value)}><option value="all">모든 제공자</option><option value="missing">미설정</option></select>
      <RefreshButton busy={query.isFetching || models.isFetching} onClick={() => { void query.refetch(); void models.refetch(); }} />
    </div>
    <ReadState query={query} label="제공자" />
    {providers && (providers.length > 0 ? <section aria-label="제공자 목록">
      <div className={`${styles.listHead} ${styles.providerRow}`} aria-hidden="true"><span>제공자</span><span>서버 설정</span><span>모델 등록</span><span /></div>
      <ul className={styles.list}>{providers.map(item => {
        const count = models.data?.models.filter(model => model.provider === item.id).length;
        return <li key={item.id} className={`${styles.dataRow} ${styles.providerRow}`}>
          <span><strong>{item.label}</strong><code>{item.key_env}</code></span>
          <Status tone={item.key_configured ? "good" : "neutral"}>{item.key_configured ? "설정됨" : "미설정"}</Status>
          <span className={styles.rowAside}>{item.discovery ? "목록 조회 지원" : "ID 직접 입력"}</span>
          <div className={styles.actions}>
            <button type="button" className={styles.textButton} aria-label={`${item.label} 등록 모델 보기`} onClick={() => showModels(item.id)}>{count == null ? "모델 보기" : `모델 ${count}개`}</button>
            <ExternalLink href={item.docs_url} newTab>문서</ExternalLink>
            <button type="button" className={styles.secondary} disabled={query.isError} aria-label={`${item.label} 모델 등록`} onClick={() => addModel(item.id)}>등록</button>
          </div>
        </li>;
      })}</ul>
    </section> : <p className={styles.empty}>{filter === "missing" ? "서버 설정이 빠진 제공자가 없습니다." : "등록된 제공자가 없습니다."}</p>)}
  </div>;
}
