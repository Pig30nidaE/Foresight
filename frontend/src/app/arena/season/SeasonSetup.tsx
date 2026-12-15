import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { CircleAlert, CircleCheck, Play } from "lucide-react";
import { createSeason } from "@/features/arena/data/api";
import { modelReason, timeControlLabel } from "@/features/arena/data/format";
import type { ArenaConfig, Benchmark, RegisteredModel, SeasonInput } from "@/features/arena/data/types";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { useArenaHref } from "../ArenaShell";
import styles from "./season.module.css";

const providers: Record<string, string> = {
  vertex: "Google Cloud · Vertex AI", google: "Google AI", anthropic: "Anthropic", openai: "OpenAI", baze: "BAZE",
};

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
  const [routes, setRoutes] = useState<Record<string, string>>({});
  const [name, setName] = useState("");
  const [legs, setLegs] = useState<1 | 2>(1);
  const [benchmark, setBenchmark] = useState<Benchmark>("timed");
  const [parallel, setParallel] = useState(config.match_concurrency);
  const [engine, setEngine] = useState(true);
  const [calls, setCalls] = useState("4");
  const catalog = new Map(config.models.map(model => [model.id, model]));
  const seats = config.season_roster.map(seat => {
    const options = seat.ids.map(id => catalog.get(id)!);
    const selected = routes[seat.api_model_id];
    const model = selected ? options.find(m => m.id === selected) : options.find(m => m.enabled) ?? options[0];
    return { ...seat, model, options };
  });
  const models = seats.flatMap(({ model }) => model?.enabled ? [model.id] : []);
  const perRound = seats.length / 2;
  const rounds = (seats.length - 1) * legs;
  const total = rounds * perRound;
  const concurrency = Math.min(config.match_concurrency, parallel);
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
  const blocked = !config.start_allowed || models.length !== seats.length || refreshing || !name.trim() || !Number.isInteger(maxCalls)
    || maxCalls < 1 || maxCalls > config.max_calls || create.isPending || create.isSuccess;

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked || !window.confirm(`‘${name.trim()}’ 시즌을 시작할까요?\n${models.length}개 모델, 총 ${total}판, 동시 최대 ${concurrency}판입니다.\n최대 ${budget}회 모델을 호출하며 실제 사용량에 따라 요금이 발생할 수 있습니다.`)) return;
    create.mutate({ name: name.trim(), models, legs, concurrency, engine, max_calls: maxCalls, benchmark });
  }

  return <form onSubmit={start} className={styles.layout}>
    <section className={styles.roster} aria-labelledby="players-title">
      <div className={styles.row}>
        <h2 id="players-title">참가 모델 <span>{models.length} / {seats.length} 준비</span></h2>
        <button type="button" disabled={refreshing} onClick={refresh}>{refreshing ? "확인 중" : "등록 상태 새로고침"}</button>
      </div>
      <p className={styles.note}>모델별로 한 팀씩, 총 6팀이 경쟁합니다. 같은 회사의 모델끼리도 대국합니다. {concurrency > perRound
        ? "두 라운드를 함께 진행해 모델마다 최대 두 판을 동시에 둡니다."
        : "한 라운드가 끝나면 다음 라운드를 시작합니다."}</p>
      <div className={styles.players}>
        {seats.map(({ name, api_model_id, model, options }) => <article key={api_model_id} className={styles.player}>
          <ModelIcon model={api_model_id} size={30} />
          <div><strong>{name}</strong><small>{model && options.length === 1 ? `${providers[model.provider]} · ${model.reasoning_effort}` : api_model_id}</small></div>
          {options.length > 1 && <select aria-label={`${name} 제공자`}
            value={model?.id ?? ""} onChange={e => setRoutes({ ...routes, [api_model_id]: e.target.value })}>
            {options.map(option => <option key={option.id} value={option.id} disabled={!option.enabled}>{providers[option.provider]} · {option.enabled ? option.reasoning_effort : availability(option)}</option>)}
          </select>}
          <p data-ready={!!model?.enabled}>{model?.enabled ? <CircleCheck size={15} /> : <CircleAlert size={15} />}{availability(model)}</p>
        </article>)}
      </div>
      {models.length !== seats.length && <p className={styles.help}><strong>여섯 모델이 모두 준비되어야 시작할 수 있습니다.</strong><br />
        Console에서 모델을 등록·활성화하고 서버의 제공자 API 키를 확인하세요. Gemini는 Vertex AI로 등록하면 Google Cloud를 우선 사용합니다.</p>}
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
      <fieldset><legend>동시 대국</legend>
        <div className={styles.choices}>{Array.from({ length: config.match_concurrency }, (_, i) => i + 1).map(value => <label key={value}>
          <input type="radio" name="parallel" checked={concurrency === value} onChange={() => setParallel(value)} />
          <span>{value}판</span>
        </label>)}</div>
      </fieldset>
      <div className={styles.plan}>
        <div className={styles.row}><strong>{rounds}라운드 · 총 {total}판</strong><span>최대 {budget}회 호출</span></div>
        <div className={styles.lanes} aria-hidden="true">{Array.from({ length: config.match_concurrency }, (_, i) => <i key={i} data-on={i < concurrency} />)}</div>
        <p className={styles.note}>모델 사용량에 따라 요금이 발생할 수 있습니다.</p>
      </div>
      {!config.start_allowed && <p role="alert">이 주소에서는 관전만 가능합니다. 로컬 대국 실행 권한이 필요합니다.</p>}
      {create.isError && <p role="alert">{startError(create.error)}</p>}
      <button className={styles.primary} disabled={blocked} type="submit"><Play size={16} fill="currentColor" />{create.isPending || create.isSuccess ? "시즌 접수 중" : "시즌 시작"}</button>
    </section>
  </form>;
}
