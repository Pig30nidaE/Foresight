"use client";

import { Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import { Radio } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import type { PieceSymbol } from "chess.js";
import VariationBoard from "./VariationBoard";
import MatchBoard, { BOARD_MOVE_MS } from "./MatchBoard";
import MatchMotion from "./MatchMotion";
import type { Attempt, EarlierTurn } from "./analysis-replay.mjs";
import EvaluationTrend from "./EvaluationTrend";
import { clockSnapshot, formatClock } from "./clock.mjs";
import { replayGame, materialAt, formatMoveTime, seekByKey, accuracyBySide, type Side } from "./replay.mjs";
import { receive, reveal, landed, type LiveMatch } from "./presentation.mjs";
import { usePrefersReducedMotion } from "@/shared/hooks/usePrefersReducedMotion";
import type { Benchmark, Match, PromptVariant, Review, ArenaEvent as Event } from "@/features/arena/data/types";
import { analysisNotice, timeControlLabel, modelReason, promptOptions } from "@/features/arena/data/format";
import { getMatch, matchStreamUrl, createMatch } from "@/features/arena/data/api";
import { ArenaLink as Link, useArenaHref } from "./ArenaShell";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { useArenaConfig, useArenaMatches } from "@/features/arena/data/queries";
import { matchOptions } from "@/features/arena/data/selectors";
import styles from "./arena.module.css";

const EMPTY_EVENTS: Event[] = [];
const EMPTY_PIECES: PieceSymbol[] = [];
const gradeNames: Record<string, string> = {
  TF: "강제 수", TH: "이론 수", T1: "탁월한 수", T2: "최선수",
  T3: "우수한 수", T4: "좋은 수", T5: "부정확한 수", T6: "실수",
};
const SIDES = ["white", "black"] as const;
const WIDE_VIEW = "(min-width: 1280px)";
function subscribeWide(notify: () => void) {
  const media = window.matchMedia(WIDE_VIEW);
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
}
const isWide = () => window.matchMedia(WIDE_VIEW).matches;
const EMPTY_REASONING: Attempt[] = [];
const pieceNames: Record<PieceSymbol, string> = { p: "폰", n: "나이트", b: "비숍", r: "룩", q: "퀸", k: "킹" };
// Solid silhouettes stay legible when stacked at score-sheet size.
const capturedShapes: Partial<Record<PieceSymbol, string>> = {
  p: "M5 22v-2c0-2 4-4 4-8H7v-2l2.5-1.5a4 4 0 1 1 5 0L17 10v2h-2c0 4 4 6 4 8v2Z",
  n: "M4 22v-2l2-2h13l2 2v2ZM6 18q0-3 4-5l2-4-6 5-4-3 5-8 3 1 2-3q9 2 7 17Z",
  b: "M4 22v-2l3-2h10l3 2v2ZM7 18l1-3q-6-5 4-14l2 2-3 6 4.5-4Q21 11 16 15l1 3Z",
  r: "M4 22v-2l2-2h12l2 2v2ZM6 18l1-9-3-2V2h4v3h2V2h4v3h2V2h4v5l-3 2 1 9Z",
  q: "M5 22v-2l2-2h10l2 2v2ZM7 18 2 6q-2-3 2-3l4 7-2-7q1-3 3-1l3 8 3-8q2-2 3 1l-2 7 4-7q4 0 2 3l-5 12Z",
};
const outcomes: Partial<Record<string, { label: string; score: string }>> = {
  "1-0": { label: "백 승리", score: "1–0" },
  "0-1": { label: "흑 승리", score: "0–1" },
  "1/2-1/2": { label: "무승부", score: "½–½" },
};

const labels: Record<string, string> = {
  completed: "종료", interrupted: "중단", limit: "한도 도달", resignation: "GG · 항복",
  checkmate: "체크메이트", stalemate: "스테일메이트", insufficient_material: "기물 부족",
  seventyfive_moves: "75수 규칙", fivefold_repetition: "동일 포지션 5회 반복",
  fifty_moves: "50수 규칙", threefold_repetition: "동일 포지션 3회 반복",
  call_limit: "모델 호출 한도 도달 (승패 없음)", invalid_move: "유효하지 않은 수로 규칙패",
  input_token_limit: "다음 요청의 입력 예산 부족 (승패 없음)", output_token_limit: "이번 차례의 출력 예산 부족 (이후 차례 예약분 제외)",
  usage_unavailable: "토큰 사용량을 확인할 수 없어 중단",
  position_complete: "한 수 비교 완료", policy_changed: "대국 규칙 변경으로 시작 중단",
  time_forfeit: "시간 초과 승패", time_insufficient_material: "시간 초과 · 상대방의 체크메이트 가능 기물 부족으로 무승부",
  engine_adjudication: "이전 규칙: 엔진 판정승 (모델 항복 아님)",
  worker_restart: "서버 재시작", operator_cancelled: "운영자가 대국을 중단했습니다", format: "수 형식 오류", illegal: "둘 수 없는 수",
  review_engine_unavailable: "분석 엔진을 사용할 수 없습니다", review_failed: "분석에 실패했습니다",
  provider_auth: "모델 제공자 인증 실패. 서버의 API 키를 확인하세요",
  provider_verification_required: "Vercel AI Gateway에 결제 수단을 등록하세요",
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
function signed(value: number | string) {
  return Number(value) > 0 ? `+${value}` : String(value).replace("-", "−");
}

function AdvantageRail({ review }: { review?: Review }) {
  let share = 50;
  let text = "—";
  let description = "엔진 평가 없음";
  if (review?.mate != null) {
    const direction = Math.sign(review.mate || ((review.wdl?.[0] ?? 0) - (review.wdl?.[2] ?? 0)));
    if (direction) {
      share = direction > 0 ? 100 : 0;
      text = `${direction > 0 ? "+" : "−"}M${Math.abs(review.mate)}`;
      description = `${direction > 0 ? "백" : "흑"} 메이트 ${Math.abs(review.mate)}`;
    }
  } else if (review?.cp != null) {
    share = 50 + 50 * Math.tanh(review.cp / 400);
    text = signed((review.cp / 100).toFixed(2));
    description = `엔진 평가 백 기준 ${text}`;
  }
  return <div className={styles.evalBar} role="img" aria-label={description}>
    <span aria-hidden="true">흑</span>
    <div className={styles.evalTrack} aria-hidden="true">
      {text !== "—" && <><div className={styles.evalFill} style={{ height: `${share}%` }} />
        <span className={styles.evalValue} style={{ top: `${Math.min(96, Math.max(4, 100 - share))}%` }}>{text}</span></>}
    </div>
    <span aria-hidden="true">백</span>
  </div>;
}

function MatchPlayer({ side, model, icon, captures, score, clock, active, noClock }: {
  side: Side; model: string; icon: string; captures: PieceSymbol[]; score: number; clock: number | null; active: boolean; noClock: boolean;
}) {
  return <div className={styles.player} data-side={side} data-active={active} role="group" aria-label={side === "white" ? "백 진영" : "흑 진영"}>
    <div className={styles.playerDetails}>
      <div className={styles.playerLogo}><ModelIcon model={icon} size={40} /></div>
      <strong title={model}>{model}</strong>
      <div className={styles.playerStats} role="img" aria-label={`기물 점수 차 ${signed(score)} · 잡은 기물: ${captures.map(piece => pieceNames[piece]).join(", ") || "없음"}`}>
        <span className={styles.captures} aria-hidden="true">
          {captures.map((piece, index) => <span key={index} data-stacked={piece === captures[index - 1]} data-kind={piece}>
            <svg viewBox="0 0 24 24"><path d={capturedShapes[piece]} /></svg>
          </span>)}
        </span>
        {score > 0 && <span className={styles.materialScore} aria-hidden="true">+{score}</span>}
      </div>
    </div>
    {noClock ? <span className={styles.infinity} aria-label="시간 제한 없음">∞</span>
      : <time className={styles.playerClock}>{clock === null ? "—:—" : formatClock(clock)}</time>}
  </div>;
}

function Arena() {
  const router = useRouter();
  const href = useArenaHref();
  const search = useSearchParams();
  const matchId = search.get("match");
  const activeMatches = useArenaMatches({ active: "all" });
  const recentMatches = useArenaMatches({ limit: 30 });
  const openedLive = useRef(false);
  useEffect(() => {
    if (openedLive.current || !activeMatches.isSuccess) return;
    openedLive.current = true;
    if (matchId || search.has("setup")) return;
    const running = activeMatches.data.matches.find(item => item.status === "running");
    if (running) router.replace(href(`/live?match=${encodeURIComponent(running.id)}`));
  }, [activeMatches.isSuccess, activeMatches.data, matchId, search, router, href]);
  const [modelOverride, setModelOverride] = useState<{ scope: string; side: Side } | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const wide = useSyncExternalStore(subscribeWide, isWide, () => false);
  const moveTable = useRef<HTMLDivElement>(null);
  const [showSetup, setShowSetup] = useState(false);
  const configQuery = useArenaConfig({ poll: !matchId || showSetup });
  const { refetch: refreshConfig } = configQuery;
  const config = configQuery.data;
  const [whiteSelection, setWhite] = useState<string | null>(null);
  const [blackSelection, setBlack] = useState<string | null>(null);
  const enabledModels = config?.models.filter(model => model.enabled) ?? [];
  const firstEnabled = enabledModels[0]?.id;
  const white = whiteSelection ?? firstEnabled ?? "";
  const black = blackSelection ?? enabledModels.find(model => model.id !== white)?.id ?? firstEnabled ?? "";
  const [requestedMaxCalls, setMaxCalls] = useState(4);
  const maxCalls = Math.min(requestedMaxCalls, config?.max_calls ?? requestedMaxCalls);
  const [benchmark, setBenchmark] = useState<Benchmark>("timed");
  const [promptVariant, setPromptVariant] = useState<PromptVariant>();
  const notice = analysisNotice(enabledModels, white, black, (promptVariant ?? config?.settings.prompt_variant) === "visual");
  const [openingSource, setOpeningSource] = useState("popular_top30");
  const [fen, setFen] = useState("");
  const [opening, setOpening] = useState("");
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);
  const [createError, setCreateError] = useState("");
  const [match, setMatch] = useState<LiveMatch | null>(null);
  const [loadErrorState, setLoadErrorState] = useState<{ id: string; message: string } | null>(null);
  const [connectionState, setConnectionState] = useState<{ id: string; status: string } | null>(null);
  const [selectedState, setSelectedState] = useState<{ id: string | null; index: number | null }>({ id: null, index: null });
  const [now, setNow] = useState(0);
  const loadError = loadErrorState?.id === matchId ? loadErrorState.message : "";
  const connection = connectionState?.id === matchId ? connectionState.status : "";
  const selected = selectedState.id === matchId ? selectedState.index : null;
  // Only measure events actually received while following this live board.
  const receipts = useRef<WeakMap<Event, number> | null>(null);
  useLayoutEffect(() => {
    receipts.current = selected === null ? new WeakMap() : null;
  }, [matchId, selected]);
  const setSelected = useCallback((index: number | null) => {
    setSelectedState({ id: matchId, index });
    setMatch(current => current && receive(current, EMPTY_EVENTS, false));
  }, [matchId]);

  const completeAnalysis = useCallback((event: Event) => {
    setMatch(current => current && reveal(current, event));
  }, []);

  useEffect(() => {
    if (!matchId || showSetup) void refreshConfig({ cancelRefetch: false });
  }, [matchId, showSetup, refreshConfig]);
  useEffect(() => {
    if (!matchId) return;
    const controller = new AbortController();
    let source: EventSource | undefined;
    let reconnect: number | undefined;
    let failures = 0;
    let frame = 0;
    let cursor = 0;
    let ended = false;
    let pending: Event[] = [];

    function flush() {
      frame = 0;
      const batch = pending;
      pending = [];
      const following = receipts.current !== null && !document.hidden;
      setMatch(current => current?.id === matchId ? receive(current, batch, following) : current);
    }

    function connect() {
      if (!matchId || document.hidden || ended || source) return;
      const stream = new EventSource(matchStreamUrl(matchId, cursor));
      source = stream;
      stream.onopen = () => {
        if (source !== stream) return;
        failures = 0;
        setConnectionState(null);
      };
      stream.onerror = () => {
        if (source !== stream) return;
        // Network interruptions reconnect natively. A failed HTTP handshake
        // leaves a CLOSED source instead; resume from our committed cursor.
        if (stream.readyState === EventSource.CLOSED) {
          source = undefined;
          if (failures >= 2) {
            setConnectionState({ id: matchId, status: "실시간 연결이 종료됐습니다. 다시 불러와 주세요." });
            return;
          }
          reconnect = window.setTimeout(connect, 3_000 * ++failures);
        }
        setConnectionState({ id: matchId, status: "연결이 끊겼습니다. 자동으로 다시 연결합니다." });
      };
      stream.onmessage = (message) => {
        if (source !== stream) return;
        let event: Event;
        try { event = JSON.parse(message.data) as Event; } catch { return; }
        if (event.seq <= cursor) return;
        cursor = event.seq;
        if (event.type === "move" && !document.hidden) receipts.current?.set(event, performance.now());
        pending.push(event);
        if (event.type === "finished") {
          ended = true;
          stream.close();
          source = undefined;
          cancelAnimationFrame(frame);
          flush();
          setConnectionState(null);
        } else if (!frame) {
          frame = requestAnimationFrame(flush);
        }
      };
    }

    function visibilityChanged() {
      if (!document.hidden) {
        connect();
        return;
      }
      // The server keeps the replay log. Commit the current frame before
      // sleeping so the next stream can resume strictly after our cursor.
      window.clearTimeout(reconnect);
      source?.close();
      source = undefined;
      cancelAnimationFrame(frame);
      flush();
    }

    getMatch(matchId, controller.signal).then(({ data }) => {
      if (controller.signal.aborted) return;
      setLoadErrorState(null);
      setConnectionState(null);
      const events = [...data.events].sort((a, b) => a.seq - b.seq);
      const played = events.filter((event) => event.type === "move");
      const openingInProgress = data.opening_draw?.line && data.status === "running"
        && events.every(event => event.type === "opening_move") && !document.hidden;
      setMatch(openingInProgress
        ? receive({ ...data, events: [], played, buffer: [], moving: null, motion: null }, events, true)
        : { ...data, events, played, buffer: [], moving: null,
          motion: !data.opening_draw?.line && data.status === "running" && !played.length ? "intro" : null });
      if (events.at(-1)?.type === "finished" || !["running", "queued"].includes(data.status)) return;
      cursor = events.at(-1)?.seq ?? 0;
      document.addEventListener("visibilitychange", visibilityChanged);
      connect();
    }).catch((error) => {
      if (!controller.signal.aborted) setLoadErrorState({ id: matchId, message: errorMessage(error) });
    });
    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", visibilityChanged);
      window.clearTimeout(reconnect);
      source?.close();
      source = undefined;
      cancelAnimationFrame(frame);
    };
  }, [matchId]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (creatingRef.current || !config || configQuery.isError || !config.start_allowed ||
        !config.models.some(model => model.id === white && model.enabled) ||
        !config.models.some(model => model.id === black && model.enabled)) return;
    creatingRef.current = true; setCreating(true); setCreateError("");
    try {
      const source = openingSource === "popular_top30" ? { opening_source: "popular_top30" as const }
        : openingSource === "manual" ? { start_fen: fen.trim() || undefined, moves: opening.trim().split(/\s+/).filter(Boolean) }
        : { moves: [] };
      const { data } = await createMatch({ white, black, benchmark, prompt_variant: promptVariant ?? config.settings.prompt_variant, max_calls: maxCalls, ...source });
      setShowSetup(false);
      router.push(href(`/live?match=${encodeURIComponent(data.id)}`));
    } catch (error) { setCreateError(errorMessage(error)); }
    finally { creatingRef.current = false; setCreating(false); }
  }

  const game = match?.id === matchId ? match : null;
  const startFen = game?.start_fen, openingMoves = game?.moves, played = game?.played;
  const openingLabels = game?.opening_positions, draw = game?.opening_draw;
  const events = game?.events ?? EMPTY_EVENTS;
  const { finished, turn, turnActive, plies, reviewByPly, forcedPlies, openingPly } = useMemo(() => {
    let openingPly = 0;
    const plies = new Map<number, { color: Side; reasoning: Attempt[] }>();
    const reviewByPly = new Map<number, Review>();
    let finished: Event | undefined, turn: Event | undefined, current: Attempt | undefined;
    let started = 0;
    let turnActive = false;
    const forcedPlies = new Set<number>();
    for (const event of events) {
      const { type, ply, data } = event;
      if (type === "opening_move") openingPly = ply;
      if (type === "move" && data.forced === true) forcedPlies.add(ply);
      if (type === "turn") {
        const color = data.color as Side;
        const entry = plies.get(ply) ?? { color, reasoning: [] };
        started = Date.parse(event.at);
        current = { attempt: Number(data.attempt), text: "", chunks: [],
          requested: typeof data.summary_requested === "boolean" ? data.summary_requested : undefined };
        entry.reasoning.push(current);
        plies.set(ply, entry);
        turn = event;
        turnActive = true;
      } else if (type === "summary" && turnActive && current && turn?.ply === ply) {
        current.text += String(data.text);
        current.chunks.push({ end: current.text.length, ms: Math.max(0, Date.parse(event.at) - started) });
      } else if (type === "attempt" || type === "move" || type === "finished") {
        if (type === "attempt" && current && turn?.ply === ply && data.attempt === current.attempt && data.analysis) {
          current.analysis = data.analysis as Attempt["analysis"];
        }
        turnActive = false;
        if (type === "finished") finished = event;
      } else if (type === "review") {
        const review = data as Review;
        if (reviewByPly.get(ply)?.stage !== "final" || review.stage === "final") reviewByPly.set(ply, review);
      }
    }
    return { finished, turn, turnActive, plies, reviewByPly, forcedPlies, openingPly };
  }, [events]);
  const replay = useMemo(() => startFen && openingMoves && played
    ? replayGame(startFen, openingMoves, played, openingLabels, draw, openingPly) : null,
    [startFen, openingMoves, played, openingLabels, draw, openingPly]);
  const runningClock = turnActive && !connection && selected === null && !!game?.settings?.time_control;
  useEffect(() => {
    if (!runningClock) return;
    let timer: number | undefined;
    function tick() {
      setNow(Date.now());
    }
    function syncClock() {
      window.clearInterval(timer);
      if (document.hidden) return;
      tick();
      timer = window.setInterval(tick, 250);
    }
    const immediate = window.setTimeout(syncClock, 0);
    document.addEventListener("visibilitychange", syncClock);
    return () => {
      document.removeEventListener("visibilitychange", syncClock);
      window.clearTimeout(immediate);
      window.clearInterval(timer);
    };
  }, [runningClock]);
  const lastIndex = replay?.moves.length ?? 0;
  const visibleIndex = Math.min(selected ?? lastIndex, lastIndex);
  const moving = game?.moving;
  useEffect(() => {
    if (!moving) return;
    // react-chessboard cancels an in-flight transition on the next FEN.
    const timer = window.setTimeout(() => setMatch(current => current && landed(current, moving)),
      reducedMotion ? 0 : BOARD_MOVE_MS + 50);
    return () => window.clearTimeout(timer);
  }, [moving, reducedMotion]);
  useEffect(() => {
    if (!replay || loadError) return;
    function navigate(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      const target = event.target;
      if (target instanceof HTMLElement && (target.isContentEditable || target.closest("input, textarea, select, [role=slider], [role=textbox]"))) return;
      const index = seekByKey(event.key, visibleIndex, lastIndex);
      if (index === undefined) return;
      event.preventDefault();
      if (index !== selected) setSelected(index);
    }
    window.addEventListener("keydown", navigate);
    return () => window.removeEventListener("keydown", navigate);
  }, [replay, visibleIndex, lastIndex, loadError, selected, setSelected]);

  useLayoutEffect(() => {
    const box = moveTable.current;
    if (!box) return;
    if (selected === null) { box.scrollTop = 0; return; }
    if (!visibleIndex) { box.scrollTop = box.scrollHeight; return; }
    const button = box.querySelector<HTMLButtonElement>('button[aria-pressed="true"]');
    if (!button) return;
    const row = button.getBoundingClientRect(), view = box.getBoundingClientRect();
    const top = view.top + (box.querySelector("thead")?.offsetHeight ?? 0);
    if (row.top < top) box.scrollTop += row.top - top;
    else if (row.bottom > view.bottom) box.scrollTop += row.bottom - view.bottom;
  }, [visibleIndex, selected, wide]);
  const selectedMove = replay?.moves[visibleIndex - 1];
  const openingLabel = replay?.openings[visibleIndex];
  const selectedPly = selectedMove?.ply ?? null;
  const displayedEvent = selectedPly === null ? undefined : played?.[selectedPly - 1];
  useLayoutEffect(() => {
    if (!displayedEvent || document.hidden) return;
    const start = receipts.current?.get(displayedEvent);
    if (start === undefined) return;
    receipts.current?.delete(displayedEvent);
    performance.clearMeasures("arena:move-commit");
    performance.measure("arena:move-commit", { start, detail: { ply: displayedEvent.ply } });
  }, [displayedEvent]);
  const timeControl = game?.settings?.time_control;
  const clock = timeControl ? clockSnapshot(events, selected === null ? undefined : selectedPly, now)
    ?? (draw?.line ? { white: timeControl.initial_ms, black: timeControl.initial_ms } : null) : null;
  const pending = selected === null && turn && turn.ply > (selectedPly ?? 0) ? turn : undefined;
  const shownPly = pending?.ply ?? selectedPly ?? 0;
  const modelScope = `${game?.id}:${selected === null ? "live" : `replay:${visibleIndex}`}`;
  const automaticTab = pending ? pending.data.color as Side
    : selectedMove?.color ?? (startFen?.split(" ")[1] === "b" ? "black" : "white");
  const modelTab = modelOverride?.scope === modelScope ? modelOverride.side : automaticTab;
  const boundary = moving ? undefined : game?.buffer[0];
  const watchingTurn = !!pending && !finished && (wide || modelTab === automaticTab) && !reducedMotion;
  useEffect(() => {
    // A forced move, a hidden tab or a terminal event without a turn has no playback to await.
    if (!boundary || watchingTurn) return;
    const timer = window.setTimeout(() => completeAnalysis(boundary), 0);
    return () => window.clearTimeout(timer);
  }, [boundary, watchingTurn, completeAnalysis]);
  const openingLength = openingMoves?.length ?? 0;
  const history = useMemo(() => {
    const earlier: Record<Side, EarlierTurn[]> = { white: [], black: [] };
    for (const [ply, entry] of plies) {
      if (ply >= shownPly - 1) break;
      const move = replay?.moves[openingLength + ply - 1];
      if (move) earlier[entry.color].push({ index: move.index + 1, label: `${move.notation} ${move.san}`, attempts: entry.reasoning });
    }
    return earlier;
  }, [shownPly, openingLength, plies, replay]);
  const thinkingSide = !finished && (turnActive || boundary?.type === "move") ? pending?.data.color : undefined;
  const accuracy = useMemo(() => wide && replay ? accuracyBySide(replay.moves, reviewByPly, forcedPlies) : null,
    [wide, replay, reviewByPly, forcedPlies]);
  const boardMaterial = useMemo(() => replay ? materialAt(replay, visibleIndex) : null, [replay, visibleIndex]);
  const points = useMemo(() => replay?.moves.flatMap((move) => {
    if (move.ply === null) return [];
    const r = reviewByPly.get(move.ply);
    return [{ ply: move.ply, notation: move.notation, san: move.san, stage: r?.stage ?? null,
      cp: r?.cp ?? null, mate: r?.mate ?? null, wdl: r?.wdl ?? null }];
  }) ?? [], [replay, reviewByPly]);
  const outcome = finished ? outcomes[String(finished.data.result)] : undefined;
  const currentStatus = turn || openingPly ? "running" : activeMatches.data?.matches.find(item => item.id === game?.id)?.status ?? game?.status;
  const waiting = !finished && currentStatus === "queued";
  const boardStatus = finished?.data.reason === "resignation" ? `${finished.data.resigned_color === "white" ? "백" : "흑"} 항복 · GG` :
    finished ? translated(finished.data.reason) : connection || (waiting ? "대기 중" :
      draw?.line && !turn && !played?.length ? `오프닝 자동 진행 · ${openingPly}/${openingLength}` : "");
  const rawStopDetails = finished?.data.reason === "provider_refusal" ? finished.data.stop_details : null;
  const stopDetails = rawStopDetails && typeof rawStopDetails === "object"
    ? rawStopDetails as { category?: unknown; explanation?: unknown } : null;
  const refusalCategory = typeof stopDetails?.category === "string" ? stopDetails.category : null;
  const refusalExplanation = typeof stopDetails?.explanation === "string" ? stopDetails.explanation : null;
  const liveModels = config?.models || [];
  const options = useMemo(() => matchOptions(activeMatches.data?.matches, recentMatches.data?.matches),
    [activeMatches.data, recentMatches.data]);

  function matchOption(item: Pick<Match, "id" | "status" | "white" | "black"> & { reason?: string }) {
    const end = item.id === game?.id ? finished?.data : undefined;
    const status = end?.status ?? item.status;
    const reason = end?.reason ?? item.reason;
    const label = reason === "resignation" || reason === "position_complete" ? translated(reason)
      : status === "running" ? "LIVE" : status === "queued" ? "대기 중" : translated(status);
    return <option key={item.id} value={item.id}>{label} · {item.id.slice(0, 6)} · {item.white} vs {item.black}</option>;
  }

  return <div className={styles.page}>
    <header className={styles.liveToolbar}>
      <h1 className={styles.liveHeading} aria-live="polite" aria-atomic="true">
        {game && !finished && !waiting && currentStatus === "running" && <Image src="/arena/live/live-dot.svg" width={10} height={10} alt="" unoptimized />}
        {finished ? outcome?.label ?? "승패 없음" : waiting ? "대기 중" : game && currentStatus === "running" ? "LIVE" : "대국 관전"}
        {outcome && <>{" "}<span className={styles.liveScore}>{outcome.score}</span></>}
      </h1>
      <div className={styles.liveActions}>
        <nav aria-label="대국 메뉴"><button type="button" onClick={() => setShowSetup((value) => !value)}>{showSetup ? "설정 닫기" : "새 대국 설정"}</button><Link href={href("/compare")}>모델 비교</Link></nav>
        <div className={styles.matchPicker}>
          <label htmlFor="arena-match">대국 선택</label>
          <select id="arena-match" value={matchId || ""} onChange={(event) => router.push(href(event.target.value ? `/live?match=${encodeURIComponent(event.target.value)}` : "/live?setup=1"))}>
            <option value="">대국을 선택하세요</option>
            {matchId && !options.some(item => item.id === matchId) &&
              (game ? matchOption(game) : <option value={matchId}>{matchId}</option>)}
            {options.map(matchOption)}
          </select>
          {(activeMatches.isError || recentMatches.isError) && <button type="button" onClick={() => { activeMatches.refetch(); recentMatches.refetch(); }}>대국 목록 다시 불러오기</button>}
        </div>
      </div>
    </header>
    <div className={matchId ? styles.watchLayout : styles.layout}>
      {(!matchId || showSetup) && <section className={styles.setup} aria-labelledby="setup-title"><h2 id="setup-title">새 대국</h2>
        <button type="button" onClick={() => void configQuery.refetch()}>모델 설정 새로고침</button>
        {configQuery.isError && <p role="alert" className={styles.error}>모델 설정을 불러오지 못했습니다. 다시 새로고침해 주세요.</p>}
        {!config && !configQuery.isError && <p>설정을 불러오는 중입니다.</p>}
        {config && <form onSubmit={create}>
          {([ ["백", white, setWhite], ["흑", black, setBlack] ] as const).map(([label, value, set]) => <label key={label}>{label} 모델<select value={value} onChange={(e) => set(e.target.value)}><option value="">모델 선택</option>{value && !liveModels.some(model => model.id === value) && <option value={value} disabled>{value} (더 이상 사용할 수 없음)</option>}{liveModels.map((model) => <option key={model.id} value={model.id} disabled={!model.enabled}>{model.id} · {model.provider} · {model.reasoning_effort}{!model.enabled ? ` (${modelReason(model.reason)})` : ""}</option>)}</select></label>)}
          <label>평가 방식<select value={benchmark} onChange={e => setBenchmark(e.target.value as Benchmark)}><option value="timed">시간제 대국</option><option value="strength">무시계 실력 평가</option></select></label>
          <p className={styles.muted}>{benchmark === "timed" ? `${timeControlLabel(config.settings.time_control)}. 모델 제공자의 응답을 기다리는 시간만 해당 모델의 시계에서 차감합니다.` : "체스 시계와 전체 시간 제한 없이 진행합니다. 호출 횟수와 서버 비활동 제한은 적용됩니다."}</p>
          <label>양쪽 공통 프롬프트<select value={promptVariant ?? config.settings.prompt_variant} onChange={e => setPromptVariant(e.target.value as PromptVariant)}>
            {promptOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
          </select></label>
          {notice && <p className={styles.muted}>{notice}</p>}
          <p className={styles.muted}>동시 진행 최대 {config.match_concurrency}판. 빈 실행 슬롯이 없으면 대기열에서 기다립니다.</p>
          <label>최대 모델 호출 횟수<input type="number" min={1} max={config.max_calls} required value={maxCalls} onChange={(e) => setMaxCalls(Number(e.target.value))} /><small>기본 4회는 짧은 시험용입니다. 한도에 도달하면 승패 없이 종료하며 호출에는 비용이 발생할 수 있습니다.</small></label>
          <button type="button" onClick={() => setMaxCalls(config.max_calls)}>긴 대국용: 서버 최대 {config.max_calls}회 선택</button>
          <p className={styles.muted}>진영별 참고량: 입력 {config.settings.token_reference.input_tokens.toLocaleString()} · 출력 {config.settings.token_reference.output_tokens.toLocaleString()} 토큰. 초과해도 대국은 계속되며, 유료 모델은 실제 사용량에 따라 과금됩니다.</p>
          <label>오프닝<select value={openingSource} onChange={e => setOpeningSource(e.target.value)}>
            <option value="popular_top30">인기 30개에서 오프닝과 라인 추첨</option>
            <option value="standard">첫 수부터 모델이 착수</option>
            <option value="manual">시작 위치 직접 입력</option>
          </select></label>
          {openingSource === "popular_top30" && <p className={styles.muted}>초기 배치부터 추첨한 ECO 라인까지 한 수씩 자동으로 둡니다. 이때는 모델을 호출하지 않고 시계도 흐르지 않습니다.</p>}
          {openingSource === "manual" && <>
            <label>시작 FEN (선택)<input value={fen} onChange={(e) => setFen(e.target.value)} placeholder="기본 시작 포지션" /></label>
            <label>시작 수순 (UCI, 공백으로 구분)<input value={opening} onChange={(e) => setOpening(e.target.value)} placeholder="예: e2e4 e7e5" /></label>
          </>}
          {!config.start_allowed && <p className={styles.error}>이 주소에서는 새 대국을 시작할 권한이 없습니다.</p>}
          {!enabledModels.length && <p className={styles.error}>선택할 수 있는 모델이 없습니다. Console에서 모델 활성화와 API 키를 확인하세요.</p>}
          {enabledModels.length > 0 && ((whiteSelection !== null && !enabledModels.some(model => model.id === white)) || (blackSelection !== null && !enabledModels.some(model => model.id === black))) && <p className={styles.error}>선택한 모델을 사용할 수 없습니다. 해당 진영의 모델을 다시 선택하세요.</p>}
          {createError && <p role="alert" className={styles.error}>{createError}</p>}
          <button className={styles.primary} disabled={creating || configQuery.isError || !config.start_allowed || !liveModels.some((model) => model.id === white && model.enabled) || !liveModels.some((model) => model.id === black && model.enabled)} type="submit">{creating ? "대국 생성 중…" : "대국 시작"}</button>
        </form>}
      </section>}
      <section className={styles.match} aria-label="대국 관전">
        {!matchId && <div className={styles.empty}><p className={styles.kicker}>MATCH / 대국 관전</p><h2>관전할 대국을 선택하세요</h2><p>위 목록에서 진행 중이거나 최근 대국을 선택할 수 있습니다.</p><Link href={href("/compare")} className={styles.link}>같은 위치에서 모델 비교하기 →</Link></div>}
        {matchId && loadError && <div role="alert" className={styles.empty}><h2>대국을 불러올 수 없습니다</h2><p>{loadError}</p><button onClick={() => window.location.reload()}>다시 불러오기</button></div>}
        {matchId && (!match || match.id !== matchId) && !loadError && <p>대국을 불러오는 중입니다.</p>}
        {game && replay && !loadError && <>
          <div className={styles.spectatorGrid} data-split={wide}>
            {(wide ? SIDES : [modelTab]).map((side) => {
              const ply = Math.max(0, side === automaticTab ? shownPly : shownPly - 1);
              const entry = plies.get(ply);
              const root = ply ? openingLength + ply - 1 : visibleIndex;
              const move = ply ? replay.moves[root] : undefined;
              return <aside key={side} className={styles.analysis} data-model={side}
                aria-label={wide ? `${side === "white" ? "백" : "흑"} 모델 대국 정보` : "모델 대국 정보"}>
                {!wide && <div className={styles.modelTabs} role="group" aria-label="모델 선택">
                  {SIDES.map(color => <button key={color} type="button" aria-pressed={side === color}
                    onClick={() => setModelOverride({ scope: modelScope, side: color })} title={game[color]}>{game[color]}</button>)}
                </div>}
                <div className={styles.station}>
                  <header className={styles.stationHead} data-side={side}>
                    <ModelIcon model={game.model_settings?.[side].api_model_id ?? game[side]} size={32} />
                    <div className={styles.stationName}>
                      <h2 title={game[side]}>{game[side]}</h2>
                      {thinkingSide === side && <span className={styles.thinking} role="status">
                        <Image className={styles.thinkingSpinner} src="/arena/live/thinking.svg" alt="" width={13} height={13} unoptimized loading="eager" />
                        <span>생각 중<span className={styles.dots} aria-hidden="true">...</span></span>
                      </span>}
                    </div>
                    {!wide && selected === null && !finished && modelOverride?.scope === modelScope &&
                      <button type="button" aria-label="자동 전환" title="차례에 따라 자동 전환" onClick={() => setModelOverride(null)}><Radio size={16} /></button>}
                  </header>
                  <VariationBoard key={`${game.id}:${side}:${ply}:${visibleIndex}:${!!finished}`}
                    rootFen={replay.positions[root]} matchFen={replay.positions[visibleIndex]}
                    model={game[side]} summaries={entry?.color === side ? entry.reasoning : EMPTY_REASONING}
                    selectedMove={move?.uci} review={reviewByPly.get(ply)} plan={move?.plan} boardId={`analysis-board-${side}`}
                    follow={watchingTurn && side === automaticTab} boundary={watchingTurn && side === automaticTab ? boundary : undefined}
                    onReady={completeAnalysis} reducedMotion={reducedMotion} history={history[side]} onSeek={setSelected} />
                </div>
              </aside>;
            })}
            <div className={styles.mainBoard} aria-label="실제 대국">
              <div className={styles.replayControls}>
                <button type="button" aria-label="이전 수" aria-keyshortcuts="ArrowLeft" title="이전 수 (←)" disabled={visibleIndex === 0}
                  onClick={() => setSelected(visibleIndex - 1)}><Image src="/arena/live/previous.svg" width={16} height={16} alt="" unoptimized loading="eager" /></button>
                <button type="button" aria-label={visibleIndex === lastIndex ? "최신 위치" : "다음 수"}
                  aria-keyshortcuts="ArrowRight" title={visibleIndex === lastIndex ? "최신 위치 (↓)" : "다음 수 (→)"} disabled={visibleIndex === lastIndex && selected === null}
                  onClick={() => setSelected(visibleIndex + 1 >= lastIndex ? null : visibleIndex + 1)}>
                  <Image src="/arena/live/next.svg" width={16} height={16} alt="" unoptimized loading="eager" />
                </button>
                <span role="status" className={styles.boardStatus} title={boardStatus}>{boardStatus}</span>
              </div>
              <MatchPlayer side="black" model={game.black} icon={game.model_settings?.black.api_model_id ?? game.black}
                captures={boardMaterial?.captured.black ?? EMPTY_PIECES} score={-(boardMaterial?.whiteScore ?? 0)}
                clock={clock?.black ?? null} active={thinkingSide === "black"} noClock={game.settings?.benchmark === "strength"} />
              <AdvantageRail review={selectedPly === null ? undefined : reviewByPly.get(selectedPly)} />
              <section key={game.id} aria-label="대국 보드" className={styles.board} aria-keyshortcuts="ArrowUp ArrowDown">
                <MatchBoard fen={replay.positions[visibleIndex]} lastMove={selectedMove?.uci}
                  live={selected === null && !finished} reducedMotion={reducedMotion} />
                {game.motion && (game.motion === "intro" || visibleIndex === lastIndex) &&
                  <MatchMotion phase={game.motion} white={game.white} black={game.black}
                    whiteIcon={game.model_settings?.white.api_model_id ?? game.white} blackIcon={game.model_settings?.black.api_model_id ?? game.black}
                    interrupted={finished?.data.status === "interrupted"} reasonLabel={boardStatus}
                    result={finished && String(finished.data.result)} reducedMotion={reducedMotion} />}
              </section>
              <MatchPlayer side="white" model={game.white} icon={game.model_settings?.white.api_model_id ?? game.white}
                captures={boardMaterial?.captured.white ?? EMPTY_PIECES} score={boardMaterial?.whiteScore ?? 0}
                clock={clock?.white ?? null} active={thinkingSide === "white"} noClock={game.settings?.benchmark === "strength"} />
            </div>
            <aside className={styles.moves} aria-label="최근 기보">
              <div className={styles.rightTabs}><span aria-current="page">기보</span><span aria-disabled="true">채팅</span></div>
              <div className={styles.opening} aria-label="오프닝" title={openingLabel?.name}>
                {openingLabel && <strong>{openingLabel.name}</strong>}
              </div>
              <div className={styles.moveTable} ref={moveTable} tabIndex={0}>
                <table><thead><tr><th scope="col" aria-label="수순" />{SIDES.map(side => {
                  const name = side === "white" ? "백" : "흑";
                  const score = accuracy?.[side];
                  return <th key={side} scope="col">{name}
                    {score != null && <span className={styles.accuracy} title={`${game[side]} 정확도`}
                      aria-label={`${name} 정확도 ${score}%`}>{score}%</span>}
                  </th>;
                })}</tr></thead>
                  <tbody>{replay.rows.map((row) => <tr key={row.number}><th scope="row">{row.number}</th>
                    {SIDES.map((side) => {
                      const move = row[side];
                      const time = formatMoveTime(move?.duration);
                      const book = draw?.line && move?.ply === null;
                      const forced = move?.ply != null && forcedPlies.has(move.ply);
                      const review = wide && move?.ply != null ? reviewByPly.get(move.ply) : undefined;
                      const grade = review?.stage === "final" ? review.grade : null;
                      return <td key={side}>{move && <button type="button"
                        aria-label={`${row.number}수 ${side === "white" ? "백" : "흑"} ${move.san}${book ? " 오프닝 자동 착수" : forced ? " 자동 착수 (유일한 합법 수)" : ""}`}
                        aria-describedby={time || grade ? `move-info-${move.index}` : undefined}
                        aria-pressed={visibleIndex === move.index + 1}
                        title={book ? "오프닝 · 모델 호출 없이 자동 착수" : forced ? "유일한 합법 수 · 자동 착수" : undefined}
                        onClick={() => setSelected(move.index + 1)}>
                        <span>{move.san}</span>
                        {book && <small className={styles.moveInfo}>자동</small>}
                        {(time || grade) && <span id={`move-info-${move.index}`} className={styles.moveInfo}>
                          {grade && <span className={styles.grade} data-grade={grade} title={gradeNames[grade]}>{grade}</span>}
                          {time && <time>{time}</time>}
                        </span>}
                      </button>}</td>;
                    })}
                  </tr>)}</tbody>
                </table>
              </div>
            </aside>
          </div>
          {(refusalCategory || refusalExplanation) && <div className={styles.muted}>
            {refusalCategory && <p>거절 분류: {refusalCategory}</p>}
            {refusalExplanation && <p>{refusalExplanation}</p>}
          </div>}
          <EvaluationTrend points={points} selectedPly={selectedPly} onSelect={(ply) => {
            const index = replay.moves.findIndex(move => move.ply === ply);
            if (index >= 0) setSelected(index + 1);
          }} />
        </>}
      </section>
    </div>
  </div>;
}

export default function ArenaPage() { return <Suspense fallback={<div>대국을 불러오는 중입니다.</div>}><Arena /></Suspense>; }
