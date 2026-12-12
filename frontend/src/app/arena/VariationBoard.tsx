"use client";

import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, Circle, ListVideo, Pause, Play, SkipBack, X } from "lucide-react";
import type { ArenaEvent, Review } from "@/features/arena/data/types";
import AnalysisBoard from "./AnalysisBoard";
import ModelTranscript from "./ModelTranscript";
import { advance, analysisAt, atReceipt, choiceFrame, frameFor, initialCursor, mentionsOf, type Attempt, type Branch, type Cursor, type EarlierTurn } from "./analysis-replay.mjs";
import styles from "./variation-board.module.css";

type Props = {
  rootFen: string;
  matchFen: string;
  boundary?: ArenaEvent;
  onReady: (event: ArenaEvent) => void;
  model: string;
  boardId: string;
  summaries: Attempt[];
  selectedMove?: string;
  review?: Review;
  follow: boolean;
  plan?: string | null;
  reducedMotion: boolean;
  history: EarlierTurn[];
  onSeek: (index: number) => void;
};

const kinds = { candidate: "후보", hypothesis: "가정", choice: "선택", threat: "위협", rejected: "기각", unverified: "미확인" };
const references: Record<string, string> = { played: "실전", best: "엔진", reply: "엔진 응수" };
const choiceLabels = { considering: "후보", reviewing: "검토 중", reviewed: "검토 완료", preferred: "선호", played: "실제 착수", rejected: "기각", alternative: "미선택" };
function title(branch: Branch) {
  if (branch.evidence && !branch.moves.length) return `${kinds[branch.evidence.kind]} · ${branch.evidence.excerpt}`;
  const source = branch.json ? "예상" : branch.evidence ? kinds[branch.evidence.kind] : references[branch.id];
  return `${source} · ${branch.moves.map(m => m.san).join(" ")}`;
}

function VariationBoard(props: Props) {
  const [attempt, setAttempt] = useState<number | null>(null);
  const record = props.summaries.find(s => s.attempt === attempt) ?? props.summaries.at(-1);
  return <section className={styles.panel} aria-label="모델 수순 분석">
    <AttemptReplay key={record?.attempt} {...props} record={record} onAttempt={setAttempt} />
  </section>;
}

function AttemptReplay({ rootFen, matchFen, boundary, onReady, boardId, model, record, selectedMove, review, follow, plan, reducedMotion, history, onSeek, summaries, onAttempt }: Props & { record?: Attempt; onAttempt: (n: number) => void }) {
  const [cursor, setCursor] = useState<Cursor>(initialCursor);
  const [lit, setLit] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const [receipt, setReceipt] = useState<number | null>(null);
  const board = useRef<HTMLDivElement>(null);
  const visible = useMemo(() => atReceipt(record, receipt), [record, receipt]);
  const settled = receipt === null && record === summaries.at(-1);
  const analysis = useMemo(() => analysisAt(rootFen, visible, settled ? selectedMove : undefined, review),
    [rootFen, visible, selectedMove, settled, review]);
  const { candidates, references: comparisons, notes, actual } = analysis;
  const automatic = follow && settled && cursor.mode === "follow";
  const { line, step, running } = frameFor(cursor, analysis, automatic);
  const synced = !running && cursor.mode !== "paused";
  const id = line?.id;
  const length = line?.moves.length ?? 0;
  const last = synced ? (actual?.fen === matchFen ? actual : undefined) : line?.moves[step - 1];
  const next = synced ? undefined : line?.moves[step];
  const evidence = synced ? undefined : line?.evidence;
  const issue = evidence && "message" in evidence ? evidence : undefined;
  const first = line?.moves[0];
  const tracked = last ?? first;
  const mentions = tracked ? mentionsOf(history, tracked) : [];
  const isEngine = id === "best" || id === "reply";
  const answer = boundary?.type === "move" ? { uci: String(boundary.data.uci), san: String(boundary.data.san) } : undefined;
  const active = running ? first?.uci : undefined;
  const { choices, remaining } = automatic || (cursor.mode === "queue" && running)
    ? choiceFrame(analysis, cursor, active, answer, lit) : { choices: analysis.choices, remaining: 0 };
  const playing = settled && running;
  const waiting = !!boundary;

  useLayoutEffect(() => {
    const box = list.current;
    const chip = box?.querySelector('[data-status="reviewing"], [data-status="played"]');
    if (!box || !chip) return;
    const view = box.getBoundingClientRect(), item = chip.getBoundingClientRect();
    if (item.top < view.top) box.scrollTop += item.top - view.top;
    else if (item.bottom > view.bottom) box.scrollTop += item.bottom - view.bottom;
  }, [active, lit, selectedMove]);

  // An SSE update may extend a line. Unrelated chunks must not restart the timer.
  useEffect(() => {
    if (!running || !id) return;
    const delay = waiting ? (step === length ? 420 : 320) : (step === length ? 800 : 540);
    const timer = window.setTimeout(() => setCursor(c => advance(c, id, step, length)), delay);
    return () => window.clearTimeout(timer);
  }, [running, id, step, length, waiting]);

  useEffect(() => {
    if (!boundary || playing) return;
    // Pausing or inspecting an earlier attempt must never stall the live game.
    const delay = !automatic ? 0 : remaining > 0 ? (lit === 0 && candidates.length ? 240 : 150) : 320;
    const timer = window.setTimeout(() => {
      if (remaining > 0) setLit(n => n + 1);
      else onReady(boundary);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [boundary, playing, automatic, remaining, lit, candidates.length, onReady]);

  function pause(position = step, branch = id) {
    setCursor(c => ({ ...c, mode: "paused", id: branch ?? null, step: position }));
  }
  function play() {
    if (running) pause();
    else if (id) setCursor({ ...cursor, mode: "once", id, step: step >= length ? 0 : step });
  }
  function options(branches: Branch[], label: string) {
    return !!branches.length && <optgroup label={label}>{branches.map(branch =>
      <option key={branch.id} value={branch.id}>{title(branch)}</option>)}</optgroup>;
  }

  return <>
    <div className={styles.scene} ref={board}>
      <AnalysisBoard id={boardId} fen={synced ? matchFen : last?.fen ?? rootFen} nextMove={id === "played" || (id === "reply" && !step) ? undefined : next}
        nextLabel={isEngine ? "엔진" : step ? "예상" : "후보"} lastMove={last}
        playedMove={!synced && !running && !step ? actual : undefined} focusSquares={issue?.squares} reducedMotion={reducedMotion}
        onInspect={() => { if (!synced || follow) pause(); }}>
        {summaries.length > 1 && <select aria-label="응답 선택" value={record?.attempt} onChange={e => onAttempt(Number(e.target.value))}>
          {summaries.map(s => <option key={s.attempt} value={s.attempt}>#{s.attempt}</option>)}
        </select>}
        {line && <select className={styles.branches} aria-label="분석 수순과 근거 선택" value={id}
          title={line.json?.join(" ") ?? issue?.message ?? title(line)} onChange={e => pause(0, e.target.value)}>
          {options(candidates, "모델 수순")}{options(notes, "원문 언급")}{options(comparisons, "실전과 엔진")}
        </select>}
      </AnalysisBoard>
      <div className={styles.controls} role="group" aria-label="분석 수순 재생">
        <button type="button" disabled={!step} aria-label="분석 원위치" title="원위치" onClick={() => pause(0)}><SkipBack /></button>
        <button type="button" disabled={!step} aria-label="분석 이전 수" title="이전 수" onClick={() => pause(step - 1)}><ChevronLeft /></button>
        <button type="button" disabled={!length} aria-label={running ? "멈춤" : "한 번 재생"} title={running ? "멈춤" : "한 번 재생"} onClick={play}>{running ? <Pause /> : <Play />}</button>
        <button type="button" disabled={step === length} aria-label="분석 다음 수" title="다음 수" onClick={() => pause(step + 1)}><ChevronRight /></button>
        <button type="button" disabled={analysis.sequence.length < 2} aria-label="전체 1회" title="후보 수순 한 번씩 재생" onClick={() => setCursor({ ...initialCursor, mode: "queue" })}><ListVideo /></button>
      </div>
      <ul className={styles.choices} aria-label="후보 수" ref={list} data-deciding={automatic && waiting}>
        {choices.map(({ move, status, id: branch }) => {
          const Icon = status === "played" || status === "preferred" ? Check : status === "rejected" || status === "alternative" ? X : Circle;
          return <li key={move.uci}><button type="button" data-status={status} aria-pressed={!synced && (branch === id || (!isEngine && move.uci === first?.uci))}
            aria-label={`${move.san} · ${choiceLabels[status]}`} title={choiceLabels[status]}
            onClick={() => pause(0, branch)}><Icon size={12} aria-hidden="true" />{move.san}</button></li>;
        })}
      </ul>
      <div className={styles.plies}>
        {length > 1 && line?.moves.map((move, i) => <button key={i} type="button" aria-pressed={step === i + 1}
          data-next={step === i} onClick={() => pause(i + 1)}>{move.san}</button>)}
      </div>
    </div>
    <ModelTranscript model={model} record={visible} evidence={evidence} receipt={receipt}
      plan={settled ? plan : undefined}
      onReceipt={index => {
        setReceipt(index);
        setCursor(previous => ({ ...initialCursor, done: previous.done, mode: index === null ? "follow" : "paused" }));
      }}
      onLocate={() => { pause(0); board.current?.scrollIntoView({ block: "nearest" }); }}>
      {mentions.length > 0 && <div className={styles.mentions} aria-label={`${tracked?.san} 이전 언급`}>
        {mentions.map(item => <button type="button" title={`${tracked?.san} 이전 언급`} key={item.index} onClick={() => onSeek(item.index)}>{item.label}</button>)}
      </div>}
    </ModelTranscript>
  </>;
}

export default memo(VariationBoard);
