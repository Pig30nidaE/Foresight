"use client";

import { useEffect, useRef, useState } from "react";
import { isAxiosError } from "axios";
import { createStudy, getStudy } from "@/features/arena/data/api";
import { useArenaConfig } from "@/features/arena/data/queries";
import type { Benchmark, PromptVariant, StudyMode as Mode, Study, Metrics } from "@/features/arena/data/types";
import { analysisNotice, timeControlLabel, modelName, modelReason, promptOptions as variants } from "@/features/arena/data/format";
import DrawnOpening from "../DrawnOpening";
import styles from "../arena.module.css";
import { ArenaLink as Link, useArenaHref } from "../ArenaShell";


const DEFAULT_MATCH_CALLS = 200;
const number = (value: number | null | undefined, digits = 1) => value == null ? "자료 없음" : value.toLocaleString("ko-KR", { maximumFractionDigits: digits });
const percent = (value: number | null) => value == null ? "자료 없음" : `${number(value * 100)}%`;
const dollars = (value: number | null) => value == null ? "자료 없음" : `$${number(value, 6)}`;

export default function ComparePage() {
  const href = useArenaHref();
  const configQuery = useArenaConfig({ poll: true });
  const config = configQuery.data;
  const [mode, setMode] = useState<Mode>("paired");
  const [whiteSelection, setWhite] = useState<string | null>(null);
  const [blackSelection, setBlack] = useState<string | null>(null);
  const enabledModels = config?.models.filter(model => model.enabled) ?? [];
  const white = whiteSelection ?? enabledModels.find(model => model.id !== blackSelection)?.id ?? "";
  const black = blackSelection ?? enabledModels.find(model => model.id !== white)?.id ?? "";
  const [openings, setOpenings] = useState("");
  const [openingSource, setOpeningSource] = useState<"popular_top30" | "manual">("popular_top30");
  const randomPair = mode === "paired" && openingSource === "popular_top30";
  const [requestedCalls, setCalls] = useState(DEFAULT_MATCH_CALLS);
  const calls = Math.min(requestedCalls, config?.max_calls ?? requestedCalls);
  const [positionCalls, setPositionCalls] = useState(1);
  const [benchmark, setBenchmark] = useState<Benchmark>("timed");
  const [pairedVariant, setPairedVariant] = useState<PromptVariant>();
  const [promptVariants, setPromptVariants] = useState<PromptVariant[]>(["baseline"]);
  const notice = analysisNotice(enabledModels, white, black, mode === "position" ? promptVariants.includes("visual") : (pairedVariant ?? config?.settings.prompt_variant) === "visual");
  const [id, setId] = useState("");
  const [study, setStudy] = useState<Study | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const generation = useRef(0);

  useEffect(() => {
    const initialStudy = new URLSearchParams(window.location.search).get("study") || "";
    if (initialStudy) queueMicrotask(() => setId(initialStudy));
  }, []);

  useEffect(() => {
    if (!id) return;
    const current = ++generation.current;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const { data } = await getStudy(id);
        if (!active || generation.current !== current) return;
        setStudy(data);
        setError("");
        if (data.matches.some((m) => !["completed", "interrupted", "limit"].includes(m.status))) {
          timer = setTimeout(refresh, 3000);
        }
      } catch {
        if (active && generation.current === current) setError("비교 결과를 불러오지 못했습니다. 주소를 확인해 주세요.");
      }
    };
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [id]);

  async function start(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!config || configQuery.isError || !config.start_allowed || starting || white === black ||
        !enabledModels.some(model => model.id === white) || !enabledModels.some(model => model.id === black) ||
        (mode === "position" && !promptVariants.length)) return;
    const lines = !randomPair && openings.trim() ? openings.trim().split("\n") : [""];
    if (lines.length > 8) { setError("시작 위치는 최대 8개까지 입력할 수 있습니다."); return; }
    const positions = lines.map((line) => {
      const [fen, ...rest] = line.split("|");
      return { start_fen: fen.trim() || null, moves: rest.join("|").trim().split(/\s+/).filter(Boolean) };
    });
    setStarting(true); setError("");
    try {
      const source = randomPair ? { opening_source: "popular_top30" } : { openings: positions };
      const { data } = await createStudy({ white, black, mode, benchmark, ...source,
        max_calls: mode === "position" ? positionCalls : calls,
        prompt_variants: mode === "position" ? promptVariants : [pairedVariant ?? config.settings.prompt_variant] });
      generation.current++; setStudy(null); setId(data.id);
      const url = new URL(window.location.href); url.searchParams.set("study", data.id);
      window.history.replaceState(null, "", url);
    } catch (err) {
      const detail = isAxiosError<{ detail?: unknown }>(err) ? err.response?.data?.detail : undefined;
      setError(typeof detail === "string" ? detail : "비교를 시작하지 못했습니다. 모델, 시작 위치와 실행 권한을 확인해 주세요.");
    } finally { setStarting(false); }
  }

  const field = "w-full rounded border border-chess-muted/40 bg-transparent px-3 py-2 text-sm focus:outline-2 focus:outline-chess-primary";
  return <div className={`${styles.page} ${styles.compare}`}>
    <header className={styles.heading}>
      <div><p className={styles.kicker}>ARENA / MODEL COMPARISON</p>
      <h1>모델 비교</h1>
      <p>같은 시작 위치에서 두 모델을 비교합니다. 대국 결과와 한 수 실험은 서로 합산하지 않습니다.</p></div>
      <nav aria-label="대국 메뉴"><Link href={href("/live")} className={styles.link}>대국 관전실로 →</Link></nav>
    </header>
    <form onSubmit={start} className={`${styles.compareForm} space-y-5`}>
      <div className="flex flex-wrap items-center gap-4"><h2>비교 설정</h2><button type="button" className={styles.link} onClick={() => void configQuery.refetch()}>모델 설정 새로고침</button></div>
      <fieldset className="space-y-2"><legend className="font-bold">비교 방식</legend>
        <div className="flex flex-wrap gap-5 text-sm">
          <label><input type="radio" name="mode" checked={mode === "paired"} onChange={() => setMode("paired")} /> 색을 바꾼 대국</label>
          <label><input type="radio" name="mode" checked={mode === "position"} onChange={() => setMode("position")} /> 같은 위치에서 한 수</label>
        </div>
        <p className="text-xs text-chess-muted">{mode === "paired" ? "각 시작 위치에서 백과 흑을 바꿔 두 판을 진행합니다." : "각 위치에서 차례인 쪽을 모델마다 한 번씩 둡니다. 호출 제한은 무승부가 아닙니다."}</p>
        <label className="block max-w-xs space-y-1 text-sm"><span>평가 방식</span><select className={field} value={benchmark} onChange={e => setBenchmark(e.target.value as Benchmark)}><option value="timed">시간제 대국</option><option value="strength">무시계 실력 평가</option></select></label>
        {config && <p className="text-xs text-chess-muted">{benchmark === "timed" ? `${timeControlLabel(config.settings.time_control)}. 모델 제공자의 응답 대기 시간만 차감합니다.` : "체스 시계와 전체 시간 제한 없이 진행합니다. 서버 비활동 제한은 적용됩니다."} 호출 횟수 소진 시 승패 없이 종료합니다. 토큰 사용량으로 대국을 중단하지 않으므로 유료 모델의 실제 비용은 달라질 수 있습니다. 동시 진행 최대 {config.match_concurrency}판이며 나머지는 대기합니다.</p>}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        {[{ label: "모델 A", value: white, set: setWhite }, { label: "모델 B", value: black, set: setBlack }].map(({ label, value, set }) => <label key={label} className="space-y-1 text-sm"><span>{label}</span><select className={field} value={value} onChange={(e) => set(e.target.value)} required><option value="">모델 선택</option>{value && !config?.models.some(model => model.id === value) && <option value={value} disabled>{modelName(value)} (더 이상 사용할 수 없음)</option>}{config?.models.map((m) => <option key={m.id} value={m.id} disabled={!m.enabled}>{modelName(m.id)} · {m.provider} · {m.reasoning_effort}{m.enabled ? "" : ` (${modelReason(m.reason)})`}</option>)}</select></label>)}
      </div>
      {mode === "paired" && config && <label className="block max-w-md space-y-1 text-sm"><span>두 판 공통 프롬프트</span>
        <select className={field} value={pairedVariant ?? config.settings.prompt_variant} onChange={e => setPairedVariant(e.target.value as PromptVariant)}>
          {variants.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      {mode === "paired" && <fieldset className="space-y-2"><legend className="font-bold">오프닝 선택</legend>
        <div className="flex flex-wrap gap-5 text-sm">
          <label><input type="radio" name="openingSource" checked={randomPair} onChange={() => setOpeningSource("popular_top30")} /> 인기 30개에서 오프닝과 라인 추첨</label>
          <label><input type="radio" name="openingSource" checked={!randomPair} onChange={() => setOpeningSource("manual")} /> 시작 위치 직접 입력</label>
        </div>
        {randomPair && <p className="max-w-prose text-sm text-chess-muted">Lichess에서 많이 둔 오프닝 30개 중 하나와 이어지는 ECO 라인을 추첨합니다. 두 판 모두 초기 배치부터 같은 라인까지 모델 호출과 시간 차감 없이 자동으로 두고 백·흑을 바꿔 비교합니다.</p>}
      </fieldset>}
      {randomPair && calls < 60 && <p className="text-xs text-chess-muted">호출 1회는 최대 한쪽의 한 수입니다. 짧은 예산에서는 대국이 끝나기 전에 승패 없이 종료될 수 있습니다.</p>}
      {!randomPair && <label className="block space-y-1 text-sm"><span>시작 위치 (최대 8개)</span><textarea className={field} rows={4} value={openings} onChange={(e) => setOpenings(e.target.value)} placeholder={'비워 두면 기본 시작 위치\n한 줄에 FEN | UCI 수순 입력, 예: | e2e4 e7e5'} /><span className="block text-xs text-chess-muted">한 줄이 한 위치입니다. FEN을 생략하려면 | 앞을 비워 두세요. 수순 없이 FEN만 입력해도 됩니다.</span></label>}
      {mode === "paired" ? <label className="block max-w-xs space-y-1 text-sm"><span>한 판당 최대 호출 수</span><input className={field} type="number" min={1} max={config?.max_calls || 200} value={calls} onChange={(e) => setCalls(Number(e.target.value))} required /></label> : <>
        <fieldset className="space-y-2"><legend className="font-bold">프롬프트 방식 (하나 이상)</legend><div className="grid gap-2 text-sm">{variants.map(variant => <label key={variant.id}><input type="checkbox" checked={promptVariants.includes(variant.id)} onChange={e => setPromptVariants(current => e.target.checked ? [...current, variant.id] : current.filter(item => item !== variant.id))} /> {variant.label}</label>)}</div><p className="text-xs text-chess-muted">각 위치와 방식마다 두 모델이 한 차례씩 둡니다.</p></fieldset>
        <label className="block max-w-xs space-y-1 text-sm"><span>모델 차례당 최대 호출 수</span><select className={field} value={positionCalls} onChange={e => setPositionCalls(Number(e.target.value))}><option value={1}>1회 · 재시도 없음</option><option value={2}>2회 · 재시도 최대 1회</option></select></label>
      </>}
      {notice && <p className={styles.muted}>{notice}</p>}
      <p className="text-sm">최대 유료 호출: {(!randomPair && openings.trim() ? openings.trim().split("\n").length : 1) * 2 * (mode === "position" ? positionCalls * promptVariants.length : calls)}회 ({mode === "position" ? "위치 × 방식 × 두 모델 × 최대 호출" : "위치 × 두 판 × 판당 최대 호출"})</p>
      <button className="rounded bg-chess-primary px-5 py-2 font-bold text-chess-bg disabled:opacity-50" disabled={!config?.start_allowed || configQuery.isError || starting || (mode === "position" && !promptVariants.length) || !config.models.some(model => model.id === white && model.enabled) || !config.models.some(model => model.id === black && model.enabled) || white === black}>{starting ? "시작 중…" : randomPair ? "오프닝 추첨하고 두 판 시작" : "비교 시작"}</button>
      {configQuery.isError && <p role="alert" className={styles.error}>모델 설정을 불러오지 못했습니다. 다시 새로고침해 주세요.</p>}
      {!config && !configQuery.isError && <p className={styles.muted}>비교 설정을 불러오는 중입니다.</p>}
      {config && !config.start_allowed && <p className={styles.error}>이 주소에서는 새 비교를 시작할 권한이 없습니다. 기존 결과는 볼 수 있습니다.</p>}
      {config && !enabledModels.length && <p className={styles.error}>선택할 수 있는 모델이 없습니다. Console에서 모델 활성화와 API 키를 확인하세요.</p>}
      {config && enabledModels.length > 0 && ((whiteSelection !== null && !enabledModels.some(model => model.id === white)) || (blackSelection !== null && !enabledModels.some(model => model.id === black))) && <p className={styles.error}>선택한 모델을 사용할 수 없습니다. 모델을 다시 선택하세요.</p>}
      {config && enabledModels.length === 1 && <p className={styles.muted}>비교하려면 서로 다른 모델 두 개를 사용할 수 있어야 합니다.</p>}
    </form>
    {error && <p role="alert" className="text-sm text-chess-loss">{error}</p>}
    {id && !study && !error && <p>결과를 불러오는 중입니다.</p>}
    {!id && !study && <section className={styles.compareEmpty}><p className={styles.kicker}>RESULTS / 비교 결과</p><h2>아직 비교 결과가 없습니다</h2><p>비교 방식을 설정하고 시작하면 대국 결과와 모델별 지표를 여기에서 볼 수 있습니다.</p></section>}
    {study && <section className={`${styles.compareResults} space-y-5`} aria-live="polite">
      <div><h2 className="text-2xl font-bold">{study.mode === "paired" ? "색을 바꾼 대국 결과" : "같은 위치 한 수 결과"}</h2><p className="mt-1 text-sm text-chess-muted">비교 ID: {study.id} · {study.matches[0]?.settings?.benchmark === "strength" ? "무시계 실력 평가 · 시계 없음" : study.matches[0]?.settings?.time_control ? `시간제 · ${timeControlLabel(study.matches[0].settings.time_control)}` : "평가 방식 정보 없음"}</p></div>
      {study.matches[0]?.opening_draw && <DrawnOpening draw={study.matches[0].opening_draw} moves={study.matches[0].moves} />}
      {(study.stats.variants && Object.keys(study.stats.variants).length > 1 ? Object.entries(study.stats.variants) : [["", study.stats.models]] as [string, Record<string, Metrics>][]).map(([variant, models]) => models && <div key={variant}>
      {variant && <h3 className="font-bold">{variants.find(item => item.id === variant)?.label ?? variant}</h3>}
      <div className="overflow-x-auto"><table className="w-full min-w-[500px] text-left text-sm"><thead><tr className="border-b border-chess-muted/40"><th className="py-2">항목</th>{Object.keys(models).map((model) => <th className="px-3 py-2" key={model}>{modelName(model)}</th>)}</tr></thead><tbody>
        {([
          ["첫 호출 성공 / 전체", (m: Metrics) => `${m.legal_first_attempts} / ${m.first_attempts} (${percent(m.first_success_rate)})`],
          ["총 호출 / 재시도 / 응답 미수신", (m: Metrics) => `${m.attempts} / ${m.retries} / ${m.interrupted_turns}`],
          ["출력 한도 실패", (m: Metrics) => `${m.output_limit_failures}`],
          ["채택된 수당 호출 (강제 수 제외)", (m: Metrics) => `${number(m.calls_per_move, 2)} (수 ${m.accepted_moves})`],
          ["첫 시도 형식 오류 / 불법 수", (m: Metrics) => `${m.first_attempt_errors.format} / ${m.first_attempt_errors.illegal}`],
          ["호출별 응답 시간 중앙값 / p95 (ms)", (m: Metrics) => `${number(m.latency_median_ms)} / ${number(m.latency_p95_ms)} (n=${m.latency_samples})`],
          ["착수 시간 중앙값 / p95 (ms)", (m: Metrics) => `${number(m.move_median_ms)} / ${number(m.move_p95_ms)} (n=${number(m.move_samples, 0)})`],
          ["호출 대기 / 첫 이벤트 / 첫 내용 중앙값 (ms)", (m: Metrics) => `${number(m.queue_median_ms)} / ${number(m.first_event_median_ms)} / ${number(m.first_content_median_ms)}`],
          ["유효 출력 토큰 속도 (토큰/초)", (m: Metrics) => number(m.effective_tokens_per_second)],
          ["입력 / 출력 / 추론 토큰", (m: Metrics) => `${number(m.tokens.input_tokens, 0)} / ${number(m.tokens.output_tokens, 0)} / ${number(m.tokens.reasoning_tokens, 0)}`],
          ["캐시 읽기 / 쓰기 입력 토큰", (m: Metrics) => `${number(m.tokens.cached_input_tokens, 0)} / ${number(m.tokens.cache_write_input_tokens, 0)}`],
          ["재시도 입력 / 출력 토큰", (m: Metrics) => `${number(m.retry_tokens?.input_tokens, 0)} / ${number(m.retry_tokens?.output_tokens, 0)}`],
          ["재시도 비용 추정 (USD)", (m: Metrics) => dollars(m.retry_estimated_cost)],
          ["알려진 비용 (USD)", (m: Metrics) => m.cost == null ? "자료 없음" : `$${number(m.cost, 6)}`],
          ["표준 요금 추정 (USD)", (m: Metrics) => dollars(m.estimated_cost)],
          ["채택된 수당 비용 / 추정 (USD)", (m: Metrics) => `${dollars(m.cost_per_move)} / ${dollars(m.estimated_cost_per_move)}`],
          ["정확도 (강제 수 제외)", (m: Metrics) => `${number(m.accuracy)} (n=${m.accuracy_samples})`],
          ["평균 기대 점수 손실", (m: Metrics) => `${number(m.expected_loss, 3)} (n=${m.expected_loss_samples})`],
          [`큰 실수 (손실 ≥ ${study.stats.large_mistake_threshold})`, (m: Metrics) => `${m.large_mistakes} / ${m.expected_loss_samples} (${percent(m.large_mistake_rate)})`],
          ["규칙패", (m: Metrics) => `${m.rule_forfeits}`],
          ...(study.mode === "paired" ? [["완료 / 전체 대국", (m: Metrics) => `${m.completed_games} / ${m.games} (${percent(m.completion_rate)})`], ["완료 대국당 비용 / 추정 (USD)", (m: Metrics) => `${dollars(m.cost_per_completed_game)} / ${dollars(m.estimated_cost_per_completed_game)}`], ["승 / 무 / 패", (m: Metrics) => `${m.wins} / ${m.draws} / ${m.losses}`], ["시간 초과 승 / 무 / 패 (전체 결과에 포함)", (m: Metrics) => m.time_wins == null || m.time_draws == null || m.time_losses == null ? "자료 없음" : `${m.time_wins} / ${m.time_draws} / ${m.time_losses}`], ["득점률", (m: Metrics) => percent(m.score)]] as [string, (m: Metrics) => string][] : []),
        ] as [string, (m: Metrics) => string][]).map(([label, value]) => <tr className="border-b border-chess-muted/20" key={label}><th className="py-2 font-normal">{label}</th>{Object.entries(models).map(([model, metrics]) => <td className="px-3 py-2" key={model}>{value(metrics)}</td>)}</tr>)}
      </tbody></table></div></div>)}
      <p className="text-xs text-chess-muted">착수 시간에는 대기와 재시도가 포함됩니다. 응답 시간은 호출 한 번을 기준으로 합니다.</p>
      {study.mode === "paired" && study.stats.paired_score_ci && <p className="text-sm text-chess-muted">{modelName(study.stats.paired_score_model ?? "")}의 시작 위치별 짝 대국 득점률 95% 구간: {study.stats.paired_score_ci.low == null ? "완료된 짝이 부족합니다" : `${percent(study.stats.paired_score_ci.low)}–${percent(study.stats.paired_score_ci.high)}`} (완료된 짝 {study.stats.paired_score_ci.samples}개, 시작 위치 단위 부트스트랩). 중단 또는 호출 제한 판이 포함된 짝은 구간에서 제외합니다.</p>}
      {study.mode === "paired" && <p className="text-sm text-chess-muted">완료된 짝 대국당 두 모델의 합산 비용 / 추정: {dollars(study.stats.paired_opening_cost)} / {dollars(study.stats.paired_opening_estimated_cost)} (USD). 미완료 짝은 제외합니다.</p>}
      <p className="text-xs text-chess-muted">토큰과 비용은 해당 집계의 모든 호출에 자료가 있을 때만 표시합니다. 수당 비용에는 실패와 미완료 대국의 호출도 포함합니다. 완료 대국당 비용은 완료된 판의 해당 모델 호출만 포함합니다. 표준 요금 추정은 실제 청구액이 아니며 캐시 할인 등을 반영하지 않을 수 있습니다. 분석이 없는 수는 정확도와 손실에서 제외합니다.</p>
      <div><h3 className="font-bold">대국 목록</h3><ul className="mt-2 space-y-2 text-sm">{study.matches.map((m) => <li key={m.id}>
        <Link className="underline" href={href(`/live?match=${encodeURIComponent(m.id)}`)}>{m.id.slice(0, 6)} · {modelName(m.white)} (백) — {modelName(m.black)} (흑)</Link>{" "}
        <span className="text-chess-muted">{m.events.at(-1)?.data.reason === "resignation" ? `${m.events.at(-1)?.data.resigned_color === "white" ? "백" : "흑"} 항복 · GG` :
          m.events.at(-1)?.data.reason === "position_complete" ? "한 수 비교 완료" :
          ({ queued: "대기 중", running: "진행 중", completed: "종료", interrupted: "중단", limit: "호출 한도" } as Record<string, string>)[m.status] ?? m.status}
          {m.settings?.prompt_variant ? ` · ${variants.find(variant => variant.id === m.settings?.prompt_variant)?.label ?? m.settings.prompt_variant}` : ""}
          {m.settings?.public_analysis && m.settings.prompt_variant !== "visual" && " · 해설"}</span>
        {m.model_settings && <p className="text-chess-muted">{(["white", "black"] as const).map(color => { const model = m.model_settings![color]; return `${color === "white" ? "백" : "흑"}: ${model.provider} / ${model.api_model_id} / 추론 ${model.reasoning_effort}`; }).join(" · ")}</p>}
      </li>)}</ul></div>
    </section>}
  </div>;
}
