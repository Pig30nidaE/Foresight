"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Chess } from "chess.js";
import VariationBoard from "./VariationBoard";
import MatchBoard from "./MatchBoard";
import ModelTranscript, { type AttemptText } from "./ModelTranscript";
import EvaluationTrend from "./EvaluationTrend";
import DrawnOpening, { type OpeningDraw } from "./DrawnOpening";
import { clockSnapshot, formatClock } from "./clock.mjs";
import { type ArenaConfig, type TimeControl, timeControlLabel } from "./config";
import api from "@/shared/lib/api";
import styles from "./arena.module.css";

type Event = { seq: number; type: string; ply: number; data: Record<string, unknown>; at: string };
type Adjudication = { win_permille: number; consecutive_plies: number } & (
  { rule: "stockfish-wdl-v1" } |
  { rule: "stockfish-decisive-v2"; min_board_ply: number; min_cp: number; min_material: number; max_mate: number }
);
type Match = { id: string; white: string; black: string; start_fen: string; moves: string[]; opening_draw?: OpeningDraw; max_calls: number; settings?: { max_output_tokens?: number; adjudication?: Adjudication; time_control?: TimeControl }; status: string; events: Event[] };
type Review = { stage: "preview" | "final"; cp: number | null; mate: number | null; wdl: number[] | null; best_uci: string | null; pv: string[]; grade: string | null; expected_loss: number | null; forced: boolean; accuracy: number | null };
const EMPTY_EVENTS: Event[] = [];
const EMPTY_ATTEMPTS: AttemptText[] = [];

function adjudicationText(rule: Adjudication) {
  const wdl = `같은 쪽의 Stockfish 추정 승률 ${(rule.win_permille / 10).toFixed(1)}% 이상`;
  if (rule.rule === "stockfish-decisive-v2") {
    return `흑의 ${rule.min_board_ply / 2}번째 수부터 ${wdl}이면서, 그쪽에 ${rule.max_mate}수 이내 강제 메이트가 있거나 엔진 평가 +${rule.min_cp / 100}폰 이상과 실제 기물 ${rule.min_material}점 이상 우세가 함께 있어야 합니다. 이 조건이 ${rule.consecutive_plies}반수 연속일 때만 판정합니다.`;
  }
  return `${wdl}이 ${rule.consecutive_plies}반수 연속이면 판정합니다.`;
}

const labels: Record<string, string> = {
  completed: "종료", interrupted: "중단", limit: "호출 한도 도달",
  checkmate: "체크메이트", stalemate: "스테일메이트", insufficient_material: "기물 부족",
  seventyfive_moves: "75수 규칙", fivefold_repetition: "동일 포지션 5회 반복",
  fifty_moves: "50수 규칙", threefold_repetition: "동일 포지션 3회 반복",
  call_limit: "모델 호출 한도 도달 (승패 없음)", invalid_move: "이전 규칙: 유효하지 않은 수로 패배",
  time_forfeit: "시간 초과 승패", time_insufficient_material: "시간 초과 · 상대방의 체크메이트 가능 기물 부족으로 무승부",
  engine_adjudication: "이전 규칙: 엔진 판정승 (모델 항복 아님)",
  worker_restart: "서버 재시작", format: "수 형식 오류", illegal: "둘 수 없는 수",
  review_engine_unavailable: "분석 엔진을 사용할 수 없습니다", review_failed: "분석에 실패했습니다",
  provider_auth: "모델 제공자 인증 실패. 서버의 API 키를 확인하세요",
  provider_unavailable: "모델 제공자를 사용할 수 없습니다",
  provider_quota: "모델 제공자 사용 한도에 도달했습니다",
  provider_rate_limit: "모델 제공자 요청 한도에 도달했습니다",
  provider_output_limit: "모델 출력 한도에 도달했습니다",
  provider_timeout: "모델 응답 시간이 초과되었습니다",
  provider_stream_interrupted: "모델 응답 연결이 끊겼습니다",
  provider_refusal: "모델이 응답을 거부했습니다",
  provider_incomplete: "모델 응답이 완료되지 않았습니다",
};
function translated(value: unknown) {
  const code = String(value ?? "");
  return labels[code] || code;
}
function modelReason(reason: string | null) {
  if (!reason) return "사용할 수 없음";
  if (reason.includes("OPENAI_API_KEY")) return "API 키가 설정되지 않음";
  if (reason.includes("allowlist")) return "운영자의 허용 목록 설정 필요";
  if (reason.includes("Native medium")) return "필요한 추론 수준을 지원하지 않음";
  if (reason.includes("Provider adapter")) return "연동 및 접근 권한 확인 전";
  return reason;
}

function errorMessage(error: unknown): string {
  const e = error as { response?: { data?: { detail?: unknown }; status?: number }; message?: string };
  const detail = e.response?.data?.detail;
  if (typeof detail === "string") {
    if (detail.includes("OPENAI_API_KEY")) return "API 키가 없습니다. 프로젝트 루트의 .env에 OPENAI_API_KEY를 설정하고 서버를 다시 시작하세요.";
    if (detail.includes("allowlist") || detail.includes("Provider adapter") || detail.includes("Native medium")) return modelReason(detail);
    return translated(detail);
  }
  return e.response?.status === 404 ? "대국을 찾을 수 없습니다. 주소의 대국 ID를 확인하세요." : e.response?.status === 422 ? "입력한 시작 포지션, 수순과 호출 횟수를 확인하세요." : e.response?.status ? `요청이 거부되었습니다 (HTTP ${e.response.status}). 모델 설정과 서버의 API 키를 확인하세요.` : "서버에 연결하지 못했습니다. API 주소와 서버 상태를 확인하세요.";
}
function score(r: Review) {
  return r.mate != null ? `백 기준 ${r.mate > 0 ? "+" : ""}${r.mate} 메이트` : r.cp != null ? `백 기준 ${r.cp > 0 ? "+" : ""}${(r.cp / 100).toFixed(2)}` : "평가 없음";
}
function uciMove(chess: Chess, uci: string) {
  return chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
}

function Arena() {
  const router = useRouter();
  const search = useSearchParams();
  const matchId = search.get("match");
  const [config, setConfig] = useState<ArenaConfig | null>(null);
  const [configError, setConfigError] = useState("");
  const [white, setWhite] = useState("");
  const [black, setBlack] = useState("");
  const [maxCalls, setMaxCalls] = useState(4);
  const [fen, setFen] = useState("");
  const [opening, setOpening] = useState("");
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);
  const [createError, setCreateError] = useState("");
  const [match, setMatch] = useState<Match | null>(null);
  const [loadErrorState, setLoadErrorState] = useState<{ id: string; message: string } | null>(null);
  const [connectionState, setConnectionState] = useState<{ id: string; status: string } | null>(null);
  const [selectedState, setSelectedState] = useState<{ id: string | null; index: number | null }>({ id: null, index: null });
  const [now, setNow] = useState(0);
  const loadError = loadErrorState?.id === matchId ? loadErrorState.message : "";
  const connection = connectionState?.id === matchId ? connectionState.status : "불러오는 중";
  const selected = selectedState.id === matchId ? selectedState.index : null;
  const setSelected = useCallback((index: number | null) => setSelectedState({ id: matchId, index }), [matchId]);

  const loadConfig = useCallback(() => {
    api.get<ArenaConfig>("/arena/config").then(({ data }) => {
      setConfigError("");
      setConfig(data);
      const enabled = data.models.filter((m) => m.enabled);
      setWhite((value) => value || enabled[0]?.id || data.models[0]?.id || "");
      setBlack((value) => value || enabled[1]?.id || enabled[0]?.id || data.models[0]?.id || "");
      setMaxCalls((value) => Math.min(value, data.max_calls));
    }).catch((error) => setConfigError(errorMessage(error)));
  }, []);
  useEffect(() => { if (!matchId) loadConfig(); }, [loadConfig, matchId]);
  useEffect(() => {
    if (!matchId) return;
    let active = true;
    let source: EventSource | undefined;
    let frame = 0;
    let pending: Event[] = [];
    function flush() {
      frame = 0;
      if (!active || !pending.length) return;
      const batch = pending;
      pending = [];
      setMatch((current) => current?.id === matchId ? { ...current, events: current.events.concat(batch) } : current);
    }
    api.get<Match>(`/arena/matches/${encodeURIComponent(matchId)}`).then(({ data }) => {
      if (!active) return;
      const events = [...data.events].sort((a, b) => a.seq - b.seq);
      setMatch({ ...data, events });
      let cursor = events.at(-1)?.seq ?? 0;
      if (events.at(-1)?.type === "finished") { setConnectionState({ id: matchId, status: "종료됨" }); return; }
      const base = String(api.defaults.baseURL || "").replace(/\/+$/, "");
      source = new EventSource(`${base}/arena/matches/${encodeURIComponent(matchId)}/stream?after=${cursor}`);
      source.onopen = () => { if (active) setConnectionState({ id: matchId, status: "실시간 연결됨" }); };
      source.onerror = () => { if (active) setConnectionState({ id: matchId, status: "연결이 끊겼습니다. 자동으로 다시 연결합니다." }); };
      source.onmessage = (message) => {
        let event: Event;
        try { event = JSON.parse(message.data) as Event; } catch { return; }
        if (!active || event.seq <= cursor) return;
        cursor = event.seq;
        pending.push(event);
        if (event.type === "finished") {
          source?.close(); cancelAnimationFrame(frame); flush(); setConnectionState({ id: matchId, status: "종료됨" });
        } else if (!frame) {
          frame = requestAnimationFrame(flush);
        }
      };
    }).catch((error) => {
      if (active) {
        setLoadErrorState({ id: matchId, message: errorMessage(error) });
        setConnectionState({ id: matchId, status: "연결 실패" });
      }
    });
    return () => { active = false; source?.close(); cancelAnimationFrame(frame); };
  }, [matchId]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (creatingRef.current || !config) return;
    creatingRef.current = true; setCreating(true); setCreateError("");
    try {
      const { data } = await api.post<{ id: string }>("/arena/matches", { white, black, max_calls: maxCalls, ...(fen.trim() ? { start_fen: fen.trim() } : {}), ...(opening.trim() ? { moves: opening.trim().split(/\s+/) } : {}) });
      router.push(`/arena?match=${encodeURIComponent(data.id)}`);
    } catch (error) { setCreateError(errorMessage(error)); }
    finally { creatingRef.current = false; setCreating(false); }
  }

  const startFen = match?.start_fen, openingMoves = match?.moves;
  const openingPosition = useMemo(() => {
    if (!startFen || !openingMoves) return null;
    const chess = new Chess(startFen);
    const positions = [chess.fen()];
    const moves: { san: string; uci: string; ply: number | null; notation: string; plan?: string | null }[] = [];
    for (const uci of openingMoves) {
      const move = uciMove(chess, uci);
      const fields = positions[positions.length - 1].split(" ");
      moves.push({ uci, san: move.san, ply: null, notation: fields[5] + (fields[1] === "w" ? "." : "...") });
      positions.push(chess.fen());
    }
    return { positions, moves };
  }, [startFen, openingMoves]);
  const replay = useMemo(() => {
    if (!openingPosition || !match || match.id !== matchId) return null;
    const positions = [...openingPosition.positions], moves = [...openingPosition.moves];
    for (const event of match.events) {
      if (event.type !== "move") continue;
      const fields = positions[positions.length - 1].split(" ");
      moves.push({ san: String(event.data.san), uci: String(event.data.uci), ply: event.ply,
        notation: fields[5] + (fields[1] === "w" ? "." : "..."), plan: event.data.plan as string | null | undefined });
      positions.push(String(event.data.fen));
    }
    return { positions, moves };
  }, [openingPosition, match, matchId]);
  const events = match?.id === matchId ? match.events : EMPTY_EVENTS;
  const finished = [...events].reverse().find((event) => event.type === "finished");
  const turn = [...events].reverse().find((event) => event.type === "turn");
  const turnActive = turn && !finished && !events.some((event) => event.seq > turn.seq && (event.type === "attempt" || event.type === "move" || event.type === "finished"));
  useEffect(() => {
    if (!turnActive) return;
    const immediate = window.setTimeout(() => setNow(Date.now()), 0);
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => {
      window.clearTimeout(immediate);
      window.clearInterval(timer);
    };
  }, [turnActive]);
  const visibleIndex = replay ? Math.min(selected ?? replay.moves.length, replay.moves.length) : 0;
  const selectedPly = replay && visibleIndex > 0 ? replay.moves[visibleIndex - 1].ply : null;
  const clock = match?.settings?.time_control ? clockSnapshot(events, selected === null ? undefined : selectedPly, now) : null;
  const reviews = events.filter((event) => event.type === "review" && event.ply === selectedPly);
  const reviewByPly = new Map<number, Event>();
  for (const event of events.filter((item) => item.type === "review")) {
    const previous = reviewByPly.get(event.ply);
    if (!previous || previous.data.stage !== "final" || event.data.stage === "final") reviewByPly.set(event.ply, event);
  }
  const turns = useMemo(() => {
    const plies = new Map<number, { color: "white" | "black"; attempts: AttemptText[] }>();
    let last: AttemptText | undefined;
    let calls = 0;
    for (const { type, ply, data } of events) {
      if (type === "turn") {
        const entry = plies.get(ply) ?? { color: data.color as "white" | "black", attempts: [] };
        last = { attempt: Number(data.attempt), text: "" };
        entry.attempts.push(last);
        plies.set(ply, entry);
        calls++;
      } else if (last && type === "summary") last.text += String(data.text);
      else if (last && type === "attempt") {
        last.status = data.error ? translated(data.error) : "응답 완료";
        last.latency = data.latency_ms as number;
        last.version = data.version as string;
        last.usage = data.usage as AttemptText["usage"];
      }
    }
    return { plies, calls };
  }, [events]);
  const unresolvedTurn = turn && !events.some((event) => event.type === "move" && event.ply === turn.ply);
  const summaryPly = selected === null && unresolvedTurn ? turn.ply : selectedPly;
  const selectedMove = replay && visibleIndex > 0 ? replay.moves[visibleIndex - 1] : undefined;
  const pendingPly = !!(selected === null && unresolvedTurn);
  const inspectedReview = selectedPly !== null ? reviewByPly.get(selectedPly)?.data as Review | undefined : undefined;
  const points = replay?.moves.flatMap((m) => {
    if (m.ply === null) return [];
    const r = reviewByPly.get(m.ply)?.data as Review | undefined;
    return [{ ply: m.ply, notation: m.notation, san: m.san, stage: r?.stage ?? null, cp: r?.cp ?? null,
      mate: r?.mate ?? null, wdl: r?.wdl ?? null }];
  }) ?? [];
  const liveModels = config?.models.filter((model) => model.enabled || model.id === "gpt-6.1-terra" || model.id === "gpt-6-luna") || [];
  const candidates = config?.models.filter((model) => !liveModels.includes(model)) || [];
  const missingKey = config?.models.some((model) => model.reason?.includes("OPENAI_API_KEY"));

  return <div className={styles.page}>
    <header className={styles.heading}><div><p className={styles.kicker}>ARENA / AI CHESS</p><h1>AI 대국 관전실</h1><p>모델의 대국과 엔진 분석을 한 수씩 살펴보세요.</p></div>
      <nav aria-label="대국 메뉴">{matchId && <Link href="/arena" className={styles.link}>새 대국 설정</Link>}<Link href="/arena/compare" className={styles.link}>오프닝 추첨 · 색 교환 두 판</Link></nav></header>
    <div className={matchId ? styles.watchLayout : styles.layout}>
      {!matchId && <section className={styles.setup} aria-labelledby="setup-title"><h2 id="setup-title">새 대국</h2>
        {configError && <p role="alert" className={styles.error}>{configError} <button type="button" onClick={() => { setConfigError(""); loadConfig(); }}>다시 시도</button></p>}
        {!config && !configError && <p>설정을 불러오는 중입니다.</p>}
        {config && <form onSubmit={create}>
          {([ ["백", white, setWhite], ["흑", black, setBlack] ] as const).map(([label, value, set]) => <label key={label}>{label} 모델<select value={value} onChange={(e) => set(e.target.value)}>{liveModels.map((model) => <option key={model.id} value={model.id} disabled={!model.enabled}>{model.id}{!model.enabled ? ` (${modelReason(model.reason)})` : ""}</option>)}</select></label>)}
          <p className={styles.muted}>{timeControlLabel(config.settings.time_control)}. 모델 제공자의 응답을 기다리는 시간만 해당 모델의 시계에서 차감합니다.</p>
          <label>최대 모델 호출 횟수<input type="number" min={1} max={config.max_calls} required value={maxCalls} onChange={(e) => setMaxCalls(Number(e.target.value))} /><small>안전 한도입니다. 둘 수 없는 응답은 다시 요청하며, 한도 소진 시 시간과 관계없이 승패 없이 종료합니다.</small></label>
          <details><summary>시작 포지션 설정</summary><label>시작 FEN (선택)<input value={fen} onChange={(e) => setFen(e.target.value)} placeholder="기본 시작 포지션" /></label><label>시작 수순 (UCI, 공백으로 구분)<input value={opening} onChange={(e) => setOpening(e.target.value)} placeholder="예: e2e4 e7e5" /></label></details>
          {missingKey && <p className={styles.error}>API 키가 없습니다. 프로젝트 루트에서 <code>.env.template</code>을 <code>.env</code>로 복사하고 <code>OPENAI_API_KEY</code>를 설정한 뒤 서버를 다시 시작하세요. 키를 브라우저에 입력하지 마세요.</p>}
          {!config.start_allowed && !missingKey && <p className={styles.error}>대국을 시작할 수 없습니다. 서버의 모델 허용 목록과 대국 설정을 확인하세요.</p>}
          {candidates.length > 0 && <details><summary>추후 지원 후보 ({candidates.length})</summary>{candidates.map((model) => <p className={styles.muted} key={model.id}>{model.id}: {modelReason(model.reason)}</p>)}</details>}
          {createError && <p role="alert" className={styles.error}>{createError}</p>}
          <button className={styles.primary} disabled={creating || !config.start_allowed || !!missingKey || !liveModels.some((model) => model.id === white && model.enabled) || !liveModels.some((model) => model.id === black && model.enabled)} type="submit">{creating ? "대국 생성 중…" : "대국 시작"}</button>
        </form>}
      </section>}
      <section className={styles.match} aria-label="대국 관전">
        {!matchId && <div className={styles.empty}><p className={styles.kicker}>MATCH / 대국 관전</p><h2>관전할 대국이 없습니다</h2><p>대국 설정에서 모델을 선택해 시작하세요. 대국 주소를 저장하면 나중에 다시 볼 수 있습니다.</p><Link href="/arena/compare" className={styles.link}>같은 위치에서 모델 비교하기 →</Link></div>}
        {matchId && loadError && <div role="alert" className={styles.empty}><h2>대국을 불러올 수 없습니다</h2><p>{loadError}</p><button onClick={() => window.location.reload()}>다시 불러오기</button></div>}
        {matchId && (!match || match.id !== matchId) && !loadError && <p>대국을 불러오는 중입니다.</p>}
        {matchId && match?.id === matchId && <><div className={styles.matchHead}><div><h2>{match.white} <span>vs</span> {match.black}</h2><p>대국 ID: {match.id}</p></div><div role="status" className={styles.status}>{connection}</div></div>
          {match.opening_draw && <DrawnOpening draw={match.opening_draw} moves={match.moves} />}
          <p className={styles.muted}>모델 호출 {turns.calls} / {match.max_calls}회 · 확정 착수 {points.length}개</p>
          {finished && <p className={styles.result}>결과: {String(finished.data.result)} · {translated(finished.data.status)} · {translated(finished.data.reason)}{(finished.data.reason === "time_forfeit" || finished.data.reason === "time_insufficient_material") && (finished.data.flagged_color === "white" || finished.data.flagged_color === "black") ? ` (${finished.data.flagged_color === "white" ? "백" : "흑"} 시간 초과)` : ""}</p>}
          {match.settings?.adjudication && <p className={styles.muted}>이전 대국 판정 기준: {adjudicationText(match.settings.adjudication)} 실제 대국 승률이나 모델의 항복을 뜻하지 않습니다.</p>}
          {finished?.data.reason === "provider_output_limit" && <p>경기 호출 횟수가 아니라 한 요청의 출력 토큰 한도에 도달했습니다{match.settings?.max_output_tokens ? ` (기본 ${match.settings.max_output_tokens.toLocaleString()}토큰, 추론 포함)` : ""}.</p>}
          {clock && <div className={styles.clocks} aria-label={selected === null ? "현재 남은 시간" : "선택한 위치의 남은 시간"}>{(["white", "black"] as const).map((color) => <div key={color} className={`${styles.clock} ${clock.active === color ? styles.clockActive : ""}`}><span>{color === "white" ? "백" : "흑"} · {match[color]}</span><strong>{formatClock(clock[color])}</strong>{clock.active === color && <small>응답 대기 중</small>}</div>)}</div>}
          {clock && selected !== null && <p className={styles.muted}>선택한 위치에서 마지막으로 확정된 시계입니다.</p>}
          {turnActive && <p className={styles.turn}>생각 중: {String(turn.data.model)} ({turn.data.color === "white" ? "백" : "흑"}), 시도 {String(turn.data.attempt)} · {Math.max(0, Math.floor((now - Date.parse(turn.at)) / 1000))}초</p>}
          <EvaluationTrend points={points} selectedPly={selectedPly} onSelect={(ply) => {
            const index = replay?.moves.findIndex((m) => m.ply === ply) ?? -1;
            if (index >= 0) setSelected(index + 1);
          }} />
          <div className={styles.boardLayout}>{replay ? <MatchBoard key={`${match.id}:${visibleIndex}`}
            fen={replay.positions[visibleIndex]} rootFen={replay.positions[Math.max(0, visibleIndex - 1)]}
            lastMove={selectedMove?.uci} pv={inspectedReview?.pv}
          /> : <p role="alert">대국 수순을 표시할 수 없습니다.</p>}
            <div className={styles.moves}><div className={styles.sectionTitle}><h3>기보</h3><button type="button" onClick={() => setSelected(null)}>최신 위치</button></div><div className={styles.moveList}><button type="button" aria-pressed={visibleIndex === 0} onClick={() => setSelected(0)}>초기 배치</button>{replay?.moves.map((move, index) => <button type="button" key={index} aria-pressed={visibleIndex === index + 1} onClick={() => setSelected(index + 1)}>{move.notation} {move.san}{move.ply === null ? " (시작 수순)" : ""}</button>)}</div>
              <h3>선택한 수의 분석</h3>{reviews.length === 0 && <p className={styles.muted}>선택한 수에 도착한 엔진 분석이 없습니다.</p>}{reviews.map((event) => { const r = event.data as Review; return <div className={styles.review} key={event.seq}><strong>{r.stage === "preview" ? "미리보기" : "최종 분석"}</strong><p>{score(r)}{r.grade ? ` · ${r.grade}` : ""}{r.forced ? " · 강제 수" : ""}</p>{r.wdl && <p>엔진 추정 백 승 / 무 / 흑 승: {r.wdl.map((x) => `${(x / 10).toFixed(1)}%`).join(" / ")} (실제 대국 확률이 아닌 포지션 평가)</p>}<p>{r.best_uci ? `최선 ${r.best_uci}` : "최선 수 없음"}{r.pv?.length ? ` · 예상 수순 ${r.pv.join(" ")}` : ""}</p>{r.expected_loss != null && <p>기대 손실 {(r.expected_loss * 100).toFixed(1)}%{r.accuracy != null ? ` · 정확도 ${r.accuracy.toFixed(1)}%` : ""}</p>}</div>; })}
              {events.filter((e) => e.type === "review_error" && e.ply === selectedPly).map((e) => <p role="alert" className={styles.error} key={e.seq}>엔진 분석 실패: {translated(e.data.reason)}</p>)}
            </div></div>
          {replay && <section className={styles.analysis} aria-labelledby="model-analysis-title">
            <h3 id="model-analysis-title">모델별 분석 보드</h3>
            <p className={styles.muted}>작은 보드는 공개 요약에 적힌 후보와 응수를 그때의 배치에서 재생합니다. 모델의 비공개 계산이나 엔진의 예측이 아니며, 실제 기보는 바뀌지 않습니다.</p>
            <div className={styles.stations}>{(["white", "black"] as const).map((color) => {
              const current = summaryPly ?? 0;
              const ply = turns.plies.get(current)?.color === color ? current : current - 1;
              const entry = turns.plies.get(ply);
              const attempts = entry?.color === color ? entry.attempts : EMPTY_ATTEMPTS;
              const offset = match.moves.length + ply - 1;
              const root = attempts.length ? replay.positions[offset] : replay.positions[visibleIndex];
              const move = attempts.length ? replay.moves[offset] : undefined;
              const previousPlan = attempts.length ? replay.moves[offset - 2]?.plan : undefined;
              const plan = move ? move.plan : previousPlan;
              const [, side, , , , number] = root.split(" ");
              const active = !!(pendingPly && turnActive && ply === current);
              const titleId = `analysis-${color}`;
              return <article key={`${match.id}:${color}:${ply}`} className={styles.station} aria-labelledby={titleId}>
                <header className={styles.stationHead}><div><span className={styles.side}>{color === "white" ? "백" : "흑"}</span><h4 id={titleId}>{match[color]}</h4></div>
                  <span className={styles.turnLabel}>{attempts.length ? `${number}${side === "w" ? "." : "..."} ${move?.san ?? (active ? "생각 중" : "착수 미확정")}` : "착수 전"}</span></header>
                {plan ? <p className={styles.plan}><strong>{move ? "다음 차례에 남긴 계획" : "이전 착수에서 이어받은 계획"}</strong>{plan}</p>
                  : move?.plan === null && previousPlan ? <p className={styles.plan}>이전 계획을 지웠습니다.</p> : null}
                <VariationBoard rootFen={root} summaries={attempts} selectedMove={move?.uci} color={color} boardId={`analysis-board-${color}`} follow={ply === current} />
                <ModelTranscript model={match[color]} attempts={attempts} live={active} />
              </article>;
            })}</div>
          </section>}
        </>}
      </section>
    </div>
  </div>;
}

export default function ArenaPage() { return <Suspense fallback={<div>대국을 불러오는 중입니다.</div>}><Arena /></Suspense>; }
