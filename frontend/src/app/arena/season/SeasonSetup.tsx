import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { CircleAlert, CircleCheck, Play } from "lucide-react";
import { createSeason, verifySeason } from "@/features/arena/data/api";
import { modelReason, timeControlLabel } from "@/features/arena/data/format";
import type { ArenaConfig, Benchmark, ReasoningEffort, RegisteredModel, SeasonCheck, SeasonInput, SeasonSelection } from "@/features/arena/data/types";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { useArenaHref } from "../ArenaShell";
import styles from "./season.module.css";

const providers: Record<string, string> = {
  vertex: "Vertex AI", google: "Google AI", anthropic: "Anthropic", openai: "OpenAI", baze: "BAZE",
  groq: "Groq", nvidia: "NVIDIA", alibaba: "Alibaba", vercel: "Vercel", cerebras: "Cerebras", lg: "LG",
};
const levels = { low: "낮음", medium: "보통", high: "높음" };
const errors: Record<string, string> = {
  provider_auth: "인증 실패", provider_quota: "사용량 소진", provider_rate_limit: "요청 한도 초과",
  provider_unavailable: "모델 접근 불가", provider_timeout: "응답 시간 초과", provider_output_limit: "출력 한도 초과",
  provider_stream_interrupted: "응답 연결 끊김", provider_refusal: "응답 거부", provider_incomplete: "응답 미완료",
  provider_verification_required: "결제 수단 확인 필요", format: "수 형식 오류", illegal: "불법 수",
};

function verificationLabel(result: SeasonCheck) {
  const label = result.move ? `검증 성공 · ${result.move}` : errors[result.error ?? ""] ?? "호출 실패";
  return `${label} · ${(result.latency_ms / 1000).toFixed(1)}초`;
}

function availability(model?: RegisteredModel) {
  if (!model) return "모델 등록 필요";
  if (model.enabled) return "준비 완료";
  if (model.reason?.includes("_API_KEY")) return "API 키 설정 필요";
  return !model.active ? "모델 활성화 필요" : modelReason(model.reason);
}

function startError(error: unknown) {
  if (!isAxiosError(error) || !error.response) return "접수 여부를 확인하지 못했습니다. 다시 시작하기 전에 시즌 기록을 확인하세요.";
  if (error.response.status === 403) return "이 주소에서는 시즌을 시작할 수 없습니다.";
  if (error.response.status === 409) return modelReason(error.response.data.detail);
  if (error.response.status === 422) return "참가 모델, 동시 대국 수와 호출 한도를 확인하세요.";
  if (error.response.status === 503) return "오프닝 자료 또는 대국 저장소를 사용할 수 없습니다.";
  return "시즌 생성에 실패했습니다. 서버 상태를 확인하세요.";
}

export default function SeasonSetup({ config, refresh, refreshing }: {
  config: ArenaConfig; refresh: () => void; refreshing: boolean;
}) {
  const href = useArenaHref();
  const router = useRouter();
  const client = useQueryClient();
  const [picks, setPicks] = useState<Record<string, string>>({});
  const [efforts, setEfforts] = useState<Record<string, ReasoningEffort>>({});
  const [name, setName] = useState("");
  const [legs, setLegs] = useState<1 | 2>(1);
  const [benchmark, setBenchmark] = useState<Benchmark>("timed");
  const [parallel, setParallel] = useState(0);
  const [engine, setEngine] = useState(true);
  const [calls, setCalls] = useState("4");
  const catalog = new Map(config.models.map(model => [model.id, model]));
  const seats = config.season_roster.map(({ ids, api_model_id: key }) => {
    const id = picks[key] ?? ids.find(id => catalog.get(id)?.enabled) ?? ids[0];
    const model = catalog.get(id);
    const options = model?.effort_options ?? [];
    const preferred = model && (efforts[model.id] ?? model.reasoning_effort);
    return { key, model, options, effort: preferred && options.includes(preferred) ? preferred : options[0] };
  });
  const selection: SeasonSelection = { models: [], reasoning_efforts: {} };
  const used = new Set<string>();
  for (const { model, effort } of seats) {
    if (!model?.enabled || used.has(model.api_model_id)) continue;
    used.add(model.api_model_id);
    selection.models.push(model.id);
    if (effort) selection.reasoning_efforts[model.id] = effort;
  }
  const { models } = selection;
  const verify = useMutation({ mutationFn: verifySeason, retry: false });
  const perRound = seats.length / 2;
  const rounds = (seats.length - 1) * legs;
  const total = rounds * perRound;
  const capacity = Math.min(total, config.match_concurrency);
  const concurrency = Math.min(capacity, parallel || capacity);
  const maxCalls = Number(calls);
  const budget = (maxCalls * total).toLocaleString("ko-KR");
  const create = useMutation({
    mutationFn: (input: SeasonInput) => createSeason(input),
    retry: false,
    onSuccess: ({ data }) => {
      void client.invalidateQueries({ queryKey: ["arena", "seasons"] });
      router.push(href(`/season?id=${data.id}`));
    },
  });
  const busy = verify.isPending || create.isPending || create.isSuccess;
  const blocked = !config.start_allowed || models.length !== seats.length || refreshing || !name.trim() || !Number.isInteger(maxCalls)
    || maxCalls < 1 || maxCalls > config.max_calls || busy;

  function checkModels() {
    if (!window.confirm(`준비된 ${models.length}개 모델에 한 번씩 실제 API 요청을 보낼까요?\n선택한 추론 수준으로 첫 수를 확인합니다. 요금이 발생할 수 있으며 대국은 생성하지 않습니다.`)) return;
    verify.mutate(selection);
  }

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked || !window.confirm(`‘${name.trim()}’ 시즌을 시작할까요?\n${models.length}개 모델, 총 ${total}판, 동시 최대 ${concurrency}판입니다.\n최대 ${budget}회 모델을 호출하며 실제 사용량에 따라 요금이 발생할 수 있습니다.`)) return;
    create.mutate({ ...selection, name: name.trim(), legs, concurrency, engine, max_calls: maxCalls, benchmark });
  }

  return <form onSubmit={start} className={styles.layout}>
    <section className={styles.roster} aria-labelledby="players-title">
      <div className={styles.row}>
        <h2 id="players-title">참가 모델 <span>{models.length} / {seats.length} 준비</span></h2>
        <div className={styles.actions}>
          <button type="button" disabled={refreshing || busy} onClick={() => { verify.reset(); refresh(); }}>{refreshing ? "확인 중" : "새로고침"}</button>
          <button className={styles.verify} type="button" disabled={!config.start_allowed || !models.length || refreshing || busy} onClick={checkModels}>
            {verify.isPending ? "호출 확인 중…" : "API 호출 검증"}
          </button>
        </div>
      </div>
      <p className={styles.note}>모델 하나가 한 팀입니다. 추론 수준은 이번 시즌에만 적용합니다. API 검증은 준비된 모델별로 한 번씩 과금될 수 있습니다.</p>
      {verify.isError && <p role="alert">검증 결과를 받지 못했습니다. 등록 상태와 권한을 확인하세요. 이미 보낸 요청은 과금될 수 있습니다.</p>}
      {verify.data && <p className={styles.checkSummary} role="status">검증 성공 {verify.data.data.filter(r => r.move).length} / {verify.data.data.length}개</p>}
      <div className={styles.players}>
        {seats.map(({ key, model, options, effort }, index) => {
          const check = verify.data?.data.find(r => r.id === model?.id);
          const ready = model?.enabled && (!check || !!check.move);
          return <article key={key} className={styles.player}>
            <div className={styles.row}>
              <strong>{model && <ModelIcon model={model.api_model_id} size={22} />}{index + 1}팀</strong>
              <p data-ready={!!ready}>{ready ? <CircleCheck size={14} /> : <CircleAlert size={14} />}
                {verify.isPending && model?.enabled ? "검증 중" : check ? verificationLabel(check) : availability(model)}</p>
            </div>
            <select aria-label={`${index + 1}팀 모델 및 제공자`} value={model?.id ?? ""} disabled={busy}
              onChange={e => { setPicks({ ...picks, [key]: e.target.value }); verify.reset(); }}>
              <option value="">모델 선택</option>
              {config.models.map(option => {
                const taken = used.has(option.api_model_id) && option.api_model_id !== model?.api_model_id;
                const status = taken ? " · 참가 중" : !option.enabled ? ` · ${availability(option)}` : "";
                return <option key={option.id} value={option.id} disabled={taken || !option.enabled}>
                  {option.api_model_id} · {providers[option.provider] ?? option.provider}{status}
                </option>;
              })}
            </select>
            <div className={styles.effort}>
              <span>추론 수준</span>
              {model && options.length ? <div className={styles.choices}>
                {options.map(value => <label key={value}>
                  <input type="radio" name={`effort-${index}`} aria-label={`${index + 1}팀 추론 ${levels[value]}`} value={value}
                    checked={effort === value} disabled={busy || !model.enabled} onChange={() => {
                      setEfforts({ ...efforts, [model.id]: value }); verify.reset();
                    }} />
                  <span>{levels[value]}</span>
                </label>)}
              </div> : <span>{model ? "제공자 기본값" : "—"}</span>}
            </div>
          </article>;
        })}
      </div>
      {models.length !== seats.length && <p className={styles.help}>서로 다른 6개 모델을 선택하세요. 비활성 모델은 Console에서 등록 상태와 API 키를 확인하세요.</p>}
    </section>
    <section className={styles.settings} aria-label="시즌 설정">
      <div className={styles.row}>
        <h2>시즌 설정</h2>
        <label className={styles.engine}><input type="checkbox" checked={engine} onChange={e => setEngine(e.target.checked)} />Stockfish 분석</label>
      </div>
      <label>시즌 이름<input required maxLength={60} placeholder="예: 봄 리그" value={name} onChange={e => setName(e.target.value)} /></label>
      <fieldset><legend>대진 방식</legend>
        <div className={styles.choices}>{([1, 2] as const).map(value => <label key={value}>
          <input type="radio" name="legs" checked={legs === value} onChange={() => setLegs(value)} />
          <span>{value === 1 ? "단판 리그" : "백·흑 교대 2판"}</span>
        </label>)}</div>
      </fieldset>
      <p className={styles.note}>인기 오프닝 30개 중 하나와 ECO 라인을 뽑아 자동으로 둡니다. {legs === 2 && "색을 바꿔도 같은 라인을 사용합니다."}</p>
      <div className={styles.fields}>
        <label>경기 시계<select value={benchmark} onChange={e => setBenchmark(e.target.value as Benchmark)}>
          <option value="timed">{timeControlLabel(config.settings.time_control)}</option><option value="strength">시간 제한 없음</option>
        </select></label>
        <label>한 판당 최대 호출 수<input type="number" min={1} max={config.max_calls} value={calls} onChange={e => setCalls(e.target.value)} required /></label>
      </div>
      <div className={styles.row}><p className={styles.note}>호출 한도에 도달하면 승패 없이 끝납니다.</p><button type="button" onClick={() => setCalls(String(config.max_calls))}>최대 {config.max_calls}회</button></div>
      <label>동시 대국
        <select name="parallel" value={parallel >= capacity ? 0 : parallel} onChange={e => setParallel(Number(e.target.value))}>
          <option value={0}>{capacity === total ? `전체 ${total}판 동시 시작` : `서버 최대 ${capacity}판`}</option>
          {Array.from({ length: capacity - 1 }, (_, i) => <option key={i} value={i + 1}>{i + 1}판씩</option>)}
        </select>
      </label>
      <div className={styles.plan}>
        <div className={styles.row}><strong>{rounds}라운드 · 총 {total}판</strong><span>최대 {budget}회 호출</span></div>
        <div className={styles.lanes} aria-hidden="true">{Array.from({ length: total }, (_, i) => <i key={i} data-on={i < concurrency} />)}</div>
        <p className={styles.note}>오프닝을 마친 경기부터 모델을 호출합니다. 서버 여유와 제공자별 요청 한도에 따라 대기할 수 있습니다.</p>
      </div>
      {!config.start_allowed && <p role="alert">이 주소에서는 관전만 가능합니다. 로컬 대국 실행 권한이 필요합니다.</p>}
      {create.isError && <p role="alert">{startError(create.error)}</p>}
      <button className={styles.primary} disabled={blocked} type="submit"><Play size={16} fill="currentColor" />{create.isPending || create.isSuccess ? "시즌 접수 중" : "시즌 시작"}</button>
    </section>
  </form>;
}
