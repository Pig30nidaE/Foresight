"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { isAxiosError } from "axios";
import api from "@/shared/lib/api";
import DrawnOpening, { type OpeningDraw } from "../DrawnOpening";
import { type ArenaConfig, timeControlLabel } from "../config";
import styles from "../arena.module.css";

type Mode = "paired" | "position";
type Metrics = {
  first_attempts: number; legal_first_attempts: number; first_attempt_errors: { format: number; illegal: number };
  attempts: number; latency_median_ms: number | null; latency_p95_ms: number | null; latency_samples: number;
  tokens: { input_tokens: number | null; output_tokens: number | null; reasoning_tokens: number | null };
  cost: number | null; estimated_cost: number | null; accuracy: number | null; accuracy_samples: number; expected_loss: number | null;
  expected_loss_samples: number; large_mistakes: number; large_mistake_rate: number | null; rule_forfeits: number; wins: number; draws: number; losses: number; score: number | null;
  time_wins?: number; time_losses?: number; time_draws?: number;
};
type Snapshot = { id: string; white: string; black: string; status: string; opening_draw?: OpeningDraw; moves: string[] };
type Study = { id: string; mode: Mode; matches: Snapshot[]; stats: { models: Record<string, Metrics>; paired_score_model: string | null; paired_score_ci: { low: number | null; high: number | null; samples: number; method: string } | null; large_mistake_threshold: number } };

const DEFAULT_MATCH_CALLS = 40;
const number = (value: number | null, digits = 1) => value == null ? "자료 없음" : value.toLocaleString("ko-KR", { maximumFractionDigits: digits });
const percent = (value: number | null) => value == null ? "자료 없음" : `${number(value * 100)}%`;

export default function ComparePage() {
  const [config, setConfig] = useState<ArenaConfig | null>(null);
  const [mode, setMode] = useState<Mode>("paired");
  const [white, setWhite] = useState("");
  const [black, setBlack] = useState("");
  const [openings, setOpenings] = useState("");
  const [openingSource, setOpeningSource] = useState<"popular_top30" | "manual">("popular_top30");
  const randomPair = mode === "paired" && openingSource === "popular_top30";
  const [calls, setCalls] = useState(DEFAULT_MATCH_CALLS);
  const [id, setId] = useState("");
  const [study, setStudy] = useState<Study | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const generation = useRef(0);

  useEffect(() => {
    const initialStudy = new URLSearchParams(window.location.search).get("study") || "";
    if (initialStudy) queueMicrotask(() => setId(initialStudy));
    api.get<ArenaConfig>("/arena/config").then(({ data }) => {
      setConfig(data);
      const enabled = data.models.filter((m) => m.enabled);
      setWhite(enabled[0]?.id || "");
      setBlack(enabled[1]?.id || "");
      setCalls(Math.min(DEFAULT_MATCH_CALLS, data.max_calls));
    }).catch(() => setError("설정을 불러오지 못했습니다. 잠시 후 다시 시도하세요."));
  }, []);

  useEffect(() => {
    if (!id) return;
    const current = ++generation.current;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const { data } = await api.get<Study>(`/arena/studies/${encodeURIComponent(id)}`);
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
    const lines = !randomPair && openings.trim() ? openings.trim().split("\n") : [""];
    if (lines.length > 8) { setError("시작 위치는 최대 8개까지 입력할 수 있습니다."); return; }
    const positions = lines.map((line) => {
      const [fen, ...rest] = line.split("|");
      return { start_fen: fen.trim() || null, moves: rest.join("|").trim().split(/\s+/).filter(Boolean) };
    });
    setStarting(true); setError("");
    try {
      const source = randomPair ? { opening_source: "popular_top30" } : { openings: positions };
      const { data } = await api.post<{ id: string }>("/arena/studies", { white, black, mode, ...source, max_calls: calls });
      generation.current++; setStudy(null); setId(data.id);
      const url = new URL(window.location.href); url.searchParams.set("study", data.id);
      window.history.replaceState(null, "", url);
    } catch (err) {
      const detail = isAxiosError<{ detail?: unknown }>(err) ? err.response?.data?.detail : undefined;
      setError(typeof detail === "string" ? detail : "비교를 시작하지 못했습니다. 모델, 시작 위치와 실행 권한을 확인해 주세요.");
    } finally { setStarting(false); }
  }

  const field = "w-full rounded border border-chess-muted/40 bg-transparent px-3 py-2 text-sm focus:outline-2 focus:outline-chess-primary";
  return <main className={`${styles.page} ${styles.compare}`}>
    <header className={styles.heading}>
      <div><p className={styles.kicker}>ARENA / MODEL COMPARISON</p>
      <h1>모델 비교</h1>
      <p>같은 시작 위치에서 두 모델을 비교합니다. 대국 결과와 한 수 실험은 서로 합산하지 않습니다.</p></div>
      <nav aria-label="대국 메뉴"><Link href="/arena" className={styles.link}>대국 관전실로 →</Link></nav>
    </header>
    <form onSubmit={start} className={`${styles.compareForm} space-y-5`}>
      <h2>비교 설정</h2>
      <fieldset className="space-y-2"><legend className="font-bold">비교 방식</legend>
        <div className="flex flex-wrap gap-5 text-sm">
          <label><input type="radio" name="mode" checked={mode === "paired"} onChange={() => setMode("paired")} /> 색을 바꾼 대국</label>
          <label><input type="radio" name="mode" checked={mode === "position"} onChange={() => setMode("position")} /> 같은 위치에서 한 수</label>
        </div>
        <p className="text-xs text-chess-muted">{mode === "paired" ? "각 시작 위치에서 백과 흑을 바꿔 두 판을 진행합니다." : "각 위치에서 차례인 쪽을 모델마다 한 번씩 둡니다. 호출 제한은 무승부가 아닙니다."}</p>
        {config && <p className="text-xs text-chess-muted">{timeControlLabel(config.settings.time_control)}. 모델 제공자의 응답 대기 시간만 차감합니다. 호출 수는 안전 한도이며 소진되면 시간과 관계없이 승패 없이 종료합니다.</p>}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        {[{ label: "모델 A", value: white, set: setWhite }, { label: "모델 B", value: black, set: setBlack }].map(({ label, value, set }) => <label key={label} className="space-y-1 text-sm"><span>{label}</span><select className={field} value={value} onChange={(e) => set(e.target.value)} required><option value="">모델 선택</option>{config?.models.map((m) => <option key={m.id} value={m.id} disabled={!m.enabled}>{m.id}{m.enabled ? "" : ` (${m.reason || "사용 불가"})`}</option>)}</select></label>)}
      </div>
      {mode === "paired" && <fieldset className="space-y-2"><legend className="font-bold">오프닝 선택</legend>
        <div className="flex flex-wrap gap-5 text-sm">
          <label><input type="radio" name="openingSource" checked={randomPair} onChange={() => setOpeningSource("popular_top30")} /> 빈도 상위 30개에서 추첨</label>
          <label><input type="radio" name="openingSource" checked={!randomPair} onChange={() => setOpeningSource("manual")} /> 시작 위치 직접 입력</label>
        </div>
        {randomPair && <p className="max-w-prose text-sm text-chess-muted">Lichess 레이팅 1000~2500 버킷의 불릿부터 클래시컬까지, 각 국면에 도달한 판 수로 순위를 냅니다. 상위 30개 중 하나를 같은 확률로 뽑아 두 판에 같은 수순을 놓고 모델의 백·흑만 바꿉니다.</p>}
      </fieldset>}
      {randomPair && calls < 60 && <p className="text-xs text-chess-muted">호출 1회는 최대 한쪽의 한 수입니다. 짧은 예산에서는 대국이 끝나기 전에 승패 없이 종료될 수 있습니다.</p>}
      {!randomPair && <label className="block space-y-1 text-sm"><span>시작 위치 (최대 8개)</span><textarea className={field} rows={4} value={openings} onChange={(e) => setOpenings(e.target.value)} placeholder={'비워 두면 기본 시작 위치\n한 줄에 FEN | UCI 수순 입력, 예: | e2e4 e7e5'} /><span className="block text-xs text-chess-muted">한 줄이 한 위치입니다. FEN을 생략하려면 | 앞을 비워 두세요. 수순 없이 FEN만 입력해도 됩니다.</span></label>}
      {mode === "paired" && <label className="block max-w-xs space-y-1 text-sm"><span>한 판당 최대 호출 수</span><input className={field} type="number" min={1} max={config?.max_calls || 200} value={calls} onChange={(e) => setCalls(Number(e.target.value))} required /></label>}
      <p className="text-sm">최대 유료 호출: {(!randomPair && openings.trim() ? openings.trim().split("\n").length : 1) * 2 * (mode === "position" ? 1 : calls)}회 (각 위치당 두 판)</p>
      <button className="rounded bg-chess-primary px-5 py-2 font-bold text-chess-bg disabled:opacity-50" disabled={!config?.start_allowed || starting || !white || !black || white === black}>{starting ? "시작 중…" : randomPair ? "오프닝 추첨하고 두 판 시작" : "비교 시작"}</button>
      {!config && !error && <p className={styles.muted}>비교 설정을 불러오는 중입니다.</p>}
      {config && !config.start_allowed && <p className={styles.error}>{config.models.some((model) => model.reason?.includes("OPENAI_API_KEY")) ? <>API 키가 없습니다. 프로젝트 루트의 <code>.env</code>에 <code>OPENAI_API_KEY</code>를 설정하고 서버를 다시 시작하세요. 키를 브라우저에 입력하지 마세요.</> : "현재 이 환경에서는 새 비교를 시작할 수 없습니다. 서버의 모델 허용 목록과 대국 설정을 확인하세요."} 기존 결과는 볼 수 있습니다.</p>}
    </form>
    {error && <p role="alert" className="text-sm text-chess-loss">{error}</p>}
    {id && !study && !error && <p>결과를 불러오는 중입니다.</p>}
    {!id && !study && <section className={styles.compareEmpty}><p className={styles.kicker}>RESULTS / 비교 결과</p><h2>아직 비교 결과가 없습니다</h2><p>비교 방식을 설정하고 시작하면 대국 결과와 모델별 지표를 여기에서 볼 수 있습니다.</p></section>}
    {study && <section className={`${styles.compareResults} space-y-5`} aria-live="polite">
      <div><h2 className="text-2xl font-bold">{study.mode === "paired" ? "색을 바꾼 대국 결과" : "같은 위치 한 수 결과"}</h2><p className="mt-1 text-sm text-chess-muted">비교 ID: {study.id}</p></div>
      {study.matches[0]?.opening_draw && <DrawnOpening draw={study.matches[0].opening_draw} moves={study.matches[0].moves} />}
      <div className="overflow-x-auto"><table className="w-full min-w-[500px] text-left text-sm"><thead><tr className="border-b border-chess-muted/40"><th className="py-2">항목</th>{Object.keys(study.stats.models).map((model) => <th className="px-3 py-2" key={model}>{model}</th>)}</tr></thead><tbody>
        {([
          ["첫 시도 합법 / 전체", (m: Metrics) => `${m.legal_first_attempts} / ${m.first_attempts}`],
          ["첫 시도 형식 오류 / 불법 수", (m: Metrics) => `${m.first_attempt_errors.format} / ${m.first_attempt_errors.illegal}`],
          ["응답 시간 중앙값 / p95 (ms)", (m: Metrics) => `${number(m.latency_median_ms)} / ${number(m.latency_p95_ms)} (n=${m.latency_samples})`],
          ["입력 / 출력 / 추론 토큰", (m: Metrics) => `${number(m.tokens.input_tokens, 0)} / ${number(m.tokens.output_tokens, 0)} / ${number(m.tokens.reasoning_tokens, 0)}`],
          ["알려진 비용 (USD)", (m: Metrics) => m.cost == null ? "자료 없음" : `$${number(m.cost, 6)}`],
          ["표준 요금 추정 (USD)", (m: Metrics) => m.cost != null || m.estimated_cost == null ? "자료 없음" : `$${number(m.estimated_cost, 6)}`],
          ["정확도 (강제 수 제외)", (m: Metrics) => `${number(m.accuracy)} (n=${m.accuracy_samples})`],
          ["평균 기대 점수 손실", (m: Metrics) => `${number(m.expected_loss, 3)} (n=${m.expected_loss_samples})`],
          [`큰 실수 (손실 ≥ ${study.stats.large_mistake_threshold})`, (m: Metrics) => `${m.large_mistakes} / ${m.expected_loss_samples} (${percent(m.large_mistake_rate)})`],
          ["규칙패 (이전 경기만)", (m: Metrics) => `${m.rule_forfeits}`],
          ...(study.mode === "paired" ? [["승 / 무 / 패", (m: Metrics) => `${m.wins} / ${m.draws} / ${m.losses}`], ["시간 초과 승 / 무 / 패 (전체 결과에 포함)", (m: Metrics) => m.time_wins == null || m.time_draws == null || m.time_losses == null ? "자료 없음" : `${m.time_wins} / ${m.time_draws} / ${m.time_losses}`], ["득점률", (m: Metrics) => percent(m.score)]] as [string, (m: Metrics) => string][] : []),
        ] as [string, (m: Metrics) => string][]).map(([label, value]) => <tr className="border-b border-chess-muted/20" key={label}><th className="py-2 font-normal">{label}</th>{Object.entries(study.stats.models).map(([model, metrics]) => <td className="px-3 py-2" key={model}>{value(metrics)}</td>)}</tr>)}
      </tbody></table></div>
      {study.mode === "paired" && study.stats.paired_score_ci && <p className="text-sm text-chess-muted">{study.stats.paired_score_model}의 시작 위치별 짝 대국 득점률 95% 구간: {study.stats.paired_score_ci.low == null ? "완료된 짝이 부족합니다" : `${percent(study.stats.paired_score_ci.low)}–${percent(study.stats.paired_score_ci.high)}`} (완료된 짝 {study.stats.paired_score_ci.samples}개, 시작 위치 단위 부트스트랩). 중단 또는 호출 제한 판이 포함된 짝은 구간에서 제외합니다.</p>}
      <p className="text-xs text-chess-muted">토큰과 비용은 모든 호출의 자료가 있을 때만 합산합니다. 표준 요금 추정은 실제 청구액이 아니며 캐시 할인 등을 반영하지 않을 수 있습니다. 분석이 없는 수는 정확도와 손실에서 제외합니다.</p>
      <div><h3 className="font-bold">대국 목록</h3><ul className="mt-2 space-y-2 text-sm">{study.matches.map((m) => <li key={m.id}><Link className="underline" href={`/arena?match=${encodeURIComponent(m.id)}`}>{m.white} (백) — {m.black} (흑)</Link> <span className="text-chess-muted">{m.status}</span></li>)}</ul></div>
    </section>}
  </main>;
}
