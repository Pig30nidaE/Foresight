"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { AnalyzedMove, BothPlayersAnalysis, MoveTier, ReviewLine } from "@/shared/types";
import { useTranslation } from "@/shared/lib/i18n";
import ChessBoard from "./ChessBoard";

const TIERS = ["theory", "forced", "insight", "best", "precise", "solid", "slip", "mistake", "collapse"] as const;
const TIER_COLORS: Record<MoveTier, string> = {
  theory: "#a78bfa", forced: "#38bdf8", insight: "#22d3ee", best: "#22c55e",
  precise: "#4ade80", solid: "#a3e635", slip: "#fbbf24", mistake: "#f97316", collapse: "#ef4444",
};
const INITIAL_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
type Filter = MoveTier | "all" | "unclassified";

function formatScore(line: ReviewLine | null | undefined): string {
  if (!line) return "—";
  if (line.mate !== null) return `${line.mate < 0 ? "−" : "+"}M${Math.abs(line.mate)}`;
  if (line.cp === null) return "—";
  return `${line.cp > 0 ? "+" : ""}${(line.cp / 100).toFixed(2)}`;
}

function TierLabel({ tier }: { tier: MoveTier | null }) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1.5 min-w-0 text-xs font-semibold text-chess-primary">
      <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ backgroundColor: tier ? TIER_COLORS[tier] : "#64748b" }} aria-hidden />
      <span>{tier ? t(`review.tier.${tier}`) : t("review.unclassified")}</span>
    </span>
  );
}

function EvaluationGraph({ moves, selected, onSelect }: { moves: AnalyzedMove[]; selected: number; onSelect: (index: number) => void }) {
  const { t } = useTranslation();
  const width = 400;
  const height = 86;
  const x = (n: number) => moves.length > 1 ? 6 + n / (moves.length - 1) * (width - 12) : width / 2;
  const values = moves.map((move) => move.played && !move.uncertainty
    ? (move.color === "white" ? move.played.expected_score : 1 - move.played.expected_score) : null);
  const y = (value: number) => 6 + (1 - value) * (height - 12);
  let path = "";
  let continuing = false;
  values.forEach((value, index) => {
    if (value === null) { continuing = false; return; }
    path += `${continuing ? "L" : "M"}${x(index)},${y(value)} `;
    continuing = true;
  });
  const point = values[selected];
  return (
    <div className="pixel-frame p-3 space-y-2 bg-chess-surface/40">
      <div className="flex items-center justify-between gap-2 text-xs font-semibold">
        <span>{t("review.graph")}</span>
        <span className="font-mono text-chess-muted">{point != null ? `${(point * 100).toFixed(1)}%` : "—"}</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t("review.graph")} className="w-full text-chess-accent">
        <path d={`M6,${height / 2} H${width - 6}`} stroke="currentColor" strokeDasharray="3 4" opacity=".3" />
        <path d={`M${x(selected)},4 V${height - 4}`} stroke="currentColor" opacity=".45" />
        <path d={path} fill="none" stroke="currentColor" strokeWidth="2.25" strokeLinejoin="round" />
        {point != null && <circle cx={x(selected)} cy={y(point)} r="4" fill="currentColor" />}
      </svg>
      <input type="range" aria-label={t("review.graphNavigate")} min={0} max={Math.max(0, moves.length - 1)} value={selected}
        onChange={(event) => onSelect(Number(event.target.value))} className="w-full accent-chess-accent" disabled={moves.length < 2} />
      <div className="flex justify-between text-[11px] text-chess-muted"><span>{t("review.first")}</span><span>{t("review.last")}</span></div>
    </div>
  );
}

export default function GameAnalysisPanel({ data, boardOrientation, onClose }: {
  data: BothPlayersAnalysis;
  boardOrientation: "white" | "black";
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [index, setIndex] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [replay, setReplay] = useState<{ uci: string; ply: number } | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef<HTMLButtonElement>(null);
  const moves = useMemo(() => [...data.white_analysis.analyzed_moves, ...data.black_analysis.analyzed_moves].sort((a, b) => a.halfmove - b.halfmove),
    [data.white_analysis.analyzed_moves, data.black_analysis.analyzed_moves]);
  const selectedIndex = Math.max(0, Math.min(index, moves.length - 1));
  const selected = moves[selectedIndex];
  const best = selected?.top_moves.find((line) => line.rank === 1);
  const line = replay ? selected?.top_moves.find((candidate) => candidate.uci === replay.uci) : undefined;
  const linePly = line && replay ? Math.min(replay.ply, line.pv.length) : 0;

  const board = useMemo(() => {
    if (!selected) return { fen: INITIAL_FEN, last: undefined, arrows: [] };
    if (!line) return { fen: selected.fen_after, last: { from: selected.uci.slice(0, 2), to: selected.uci.slice(2, 4) }, arrows: [] };
    const position = new Chess(selected.fen_before);
    for (const uci of line.pv.slice(0, linePly)) {
      position.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    }
    const previous = linePly > 0 ? line.pv[linePly - 1] : null;
    const next = line.pv[linePly];
    return {
      fen: position.fen(), last: previous ? { from: previous.slice(0, 2), to: previous.slice(2, 4) } : undefined,
      arrows: next ? [{ startSquare: next.slice(0, 2), endSquare: next.slice(2, 4), color: "rgba(16,185,129,0.8)" }] : [],
    };
  }, [selected, line, linePly]);

  const selectMove = (next: number) => {
    setIndex(Math.max(0, Math.min(next, moves.length - 1)));
    setReplay(null);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.matches("input,select,textarea,button,[contenteditable]")) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      setIndex((value) => Math.max(0, Math.min(value + (event.key === "ArrowRight" ? 1 : -1), moves.length - 1)));
      setReplay(null);
      setFilter("all");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moves.length]);

  useEffect(() => {
    const container = listRef.current;
    const element = selectedRef.current;
    if (!container || !element) return;
    const c = container.getBoundingClientRect();
    const e = element.getBoundingClientRect();
    if (e.top < c.top) container.scrollTop += e.top - c.top;
    else if (e.bottom > c.bottom) container.scrollTop += e.bottom - c.bottom;
  }, [selectedIndex, filter]);

  const nextKey = moves.findIndex((move, n) => n > selectedIndex && (move.tier === "insight" || move.tier === "mistake" || move.tier === "collapse"));
  const opening = data.opening;
  const moveText = selected ? `${selected.move_number}${selected.color === "white" ? "." : "..."} ${selected.san}` : "—";

  return (
    <div className="pixel-frame bg-chess-bg p-3 sm:p-5 space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-chess-border pb-3">
        <div className="min-w-0">
          <h1 className="font-pixel text-lg font-bold text-chess-primary">{t("ga.title")}</h1>
          <p className="text-xs text-chess-muted mt-1">{data.phase === "preview" ? t("review.previewResult") : t("review.finalResult")} · {t("review.targetDepth").replace("{depth}", String(data.depth))}</p>
          <p className="text-[11px] text-chess-muted mt-1">{data.engine} · {t("review.nodeBudget").replace("{nodes}", data.nodes_budget.toLocaleString())}</p>
        </div>
        <button type="button" onClick={onClose} className="pixel-btn px-3 py-2 text-xs">{t("ga.close")}</button>
      </header>
      <div className="grid grid-cols-2 gap-2 sm:gap-4">
        {[data.white_analysis, data.black_analysis].map((player) => (
          <div key={player.color} className="pixel-frame p-3 bg-chess-surface/65 flex flex-col sm:flex-row sm:items-center gap-2 min-w-0">
            <div className="flex items-center gap-2 min-w-0 grow">
              <span className={`block w-3 h-3 shrink-0 border border-chess-border ${player.color === "white" ? "bg-white" : "bg-neutral-900"}`} aria-hidden />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold" title={player.username}>{player.username}</p>
                <p className="text-[11px] text-chess-muted">{t("ga.accuracy")}</p>
              </div>
            </div>
            <span className="text-lg font-bold tabular-nums text-chess-accent">{player.accuracy === null ? "—" : `${player.accuracy.toFixed(1)}%`}</span>
          </div>
        ))}
      </div>
      {opening?.name && <p className="text-xs sm:text-sm text-chess-muted"><strong className="text-chess-primary">{t("ga.opening")}</strong> {opening.name}{opening.eco ? ` (${opening.eco})` : ""}</p>}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,400px)_minmax(0,1fr)] gap-4">
        <div className="space-y-3 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono font-semibold text-sm">{moveText}</span>
            {selected && <TierLabel tier={selected.tier} />}
          </div>
          <div className="relative w-full max-w-[400px] mx-auto">
            <ChessBoard fen={board.fen} size={400} orientation={boardOrientation} lastMove={board.last} arrows={board.arrows} />
          </div>
          {line ? (
            <div className="flex flex-wrap justify-center items-center gap-2 text-xs">
              <button type="button" className="pixel-btn px-3 py-2" disabled={linePly === 0} onClick={() => setReplay({ uci: line.uci, ply: linePly - 1 })} aria-label={t("review.prevLine")}>‹</button>
              <span className="text-chess-muted tabular-nums">{t("review.suggestedLine")} {linePly}/{line.pv.length}</span>
              <button type="button" className="pixel-btn px-3 py-2" disabled={linePly === line.pv.length} onClick={() => setReplay({ uci: line.uci, ply: linePly + 1 })} aria-label={t("review.nextLine")}>›</button>
              <button type="button" className="pixel-btn px-3 py-2 text-chess-accent" onClick={() => setReplay(null)}>{t("review.backToGame")}</button>
            </div>
          ) : (
            <div className="grid grid-cols-4 gap-2 text-center text-xs">
              <button type="button" className="pixel-btn py-2 disabled:opacity-40" disabled={selectedIndex === 0} onClick={() => { selectMove(0); setFilter("all"); }} aria-label={t("review.first")}>|‹</button>
              <button type="button" className="pixel-btn py-2 disabled:opacity-40" disabled={selectedIndex === 0} onClick={() => { selectMove(selectedIndex - 1); setFilter("all"); }} aria-label={t("ga.aria.prevMove")}>‹</button>
              <button type="button" className="pixel-btn py-2 disabled:opacity-40" disabled={selectedIndex >= moves.length - 1} onClick={() => { selectMove(selectedIndex + 1); setFilter("all"); }} aria-label={t("ga.aria.nextMove")}>›</button>
              <button type="button" className="pixel-btn py-2 disabled:opacity-40" disabled={selectedIndex >= moves.length - 1} onClick={() => { selectMove(moves.length - 1); setFilter("all"); }} aria-label={t("review.last")}>›|</button>
            </div>
          )}
          <EvaluationGraph moves={moves} selected={selectedIndex} onSelect={(value) => { selectMove(value); setFilter("all"); }} />
        </div>

        <div className="min-w-0 space-y-3">
          {selected && (
            <div className="pixel-frame p-3 space-y-3 bg-chess-surface/35" style={selected.tier === "insight" || selected.tier === "collapse" ? { borderLeft: `3px solid ${TIER_COLORS[selected.tier]}` } : undefined}>
              <div className="flex flex-wrap justify-between items-center gap-2">
                <TierLabel tier={selected.tier} />
                <button type="button" disabled={nextKey < 0} className="pixel-btn px-3 py-1.5 text-xs disabled:opacity-40" onClick={() => { selectMove(nextKey); setFilter("all"); }}>{t("review.nextKey")}</button>
              </div>
              <p className="text-sm text-chess-muted">
                {selected.tier ? t(`review.desc.${selected.tier}`) : t("review.uncertainDesc")}
                {selected.is_only_best && <span className="ml-2 font-semibold text-chess-accent">{t("ga.onlyBest")}</span>}
              </p>
              <div className="grid grid-cols-3 gap-2 border-t border-chess-border pt-3">
                <div><p className="text-[11px] text-chess-muted">{t("review.played")}</p><p className="font-mono font-semibold">{formatScore(selected.played)} {selected.played && <span className="text-[10px] text-chess-muted">d{selected.played.depth}</span>}</p></div>
                <div><p className="text-[11px] text-chess-muted">{t("review.best")}</p><p className="font-mono font-semibold">{formatScore(best)} {best && <span className="text-[10px] text-chess-muted">d{best.depth}</span>}</p></div>
                <div><p className="text-[11px] text-chess-muted">{t("review.qualityLoss")}</p><p className="font-mono font-semibold">{selected.quality_loss === null ? "—" : `${(selected.quality_loss * 100).toFixed(1)}%`}</p></div>
              </div>
              <p className="text-xs text-chess-muted tabular-nums">{t("review.pointsLoss")}: {selected.expected_score_loss === null ? "—" : `${(selected.expected_score_loss * 100).toFixed(1)} pp`}</p>
              {selected.refined && <p className="text-xs text-chess-muted">{t("review.refined")}</p>}
              {selected.played && !selected.uncertainty && <p className="text-xs text-chess-muted tabular-nums">{t("review.wdl")} {([selected.played.wdl.wins, selected.played.wdl.draws, selected.played.wdl.losses]).map((value) => `${(value / 10).toFixed(1)}%`).join(" / ")}</p>}
            </div>
          )}
          {selected && selected.top_moves.length > 0 && (
            <div className="pixel-frame bg-chess-surface/35 overflow-hidden">
              <h2 className="font-semibold text-sm px-3 py-2 border-b border-chess-border">{t("review.engineLines")}</h2>
              {selected.top_moves.map((candidate) => (
                <button type="button" key={candidate.uci} onClick={() => setReplay({ uci: candidate.uci, ply: 0 })}
                  aria-pressed={line?.uci === candidate.uci} className={`block w-full text-left px-3 py-2 border-b last:border-b-0 border-chess-border/60 ${line?.uci === candidate.uci ? "bg-chess-accent/15" : "hover:bg-chess-surface"}`}>
                  <span className="flex items-center justify-between gap-2 text-sm font-semibold"><span>{candidate.rank}. {candidate.san}</span><span className="font-mono tabular-nums">{formatScore(candidate)} <span className="text-[10px] text-chess-muted">d{candidate.depth}</span></span></span>
                  <span className="block truncate text-xs text-chess-muted mt-1" title={candidate.pv_san}>{candidate.pv_san}</span>
                </button>
              ))}
            </div>
          )}
          <div className="pixel-frame bg-chess-surface/35 overflow-hidden">
            <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-chess-border">
              <h2 className="font-semibold text-sm">{t("ga.movesList")}</h2>
              <select aria-label={t("review.filter")} value={filter} onChange={(event) => setFilter(event.target.value as Filter)} className="border border-chess-border bg-chess-bg text-xs px-2 py-1 max-w-[60%]">
                <option value="all">{t("ga.all")}</option>
                {TIERS.map((tier) => <option key={tier} value={tier}>{t(`review.tier.${tier}`)}</option>)}
                <option value="unclassified">{t("review.unclassified")}</option>
              </select>
            </div>
            <div ref={listRef} className="max-h-[260px] overflow-y-auto divide-y divide-chess-border/45">
              {moves.map((move, n) => {
                if (filter !== "all" && (filter === "unclassified" ? move.tier !== null : move.tier !== filter)) return null;
                return (
                  <button key={move.halfmove} type="button" ref={n === selectedIndex ? selectedRef : null} aria-pressed={n === selectedIndex} onClick={() => selectMove(n)}
                    className={`w-full grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-1.5 px-3 py-2 text-left text-xs border-l-2 ${n === selectedIndex ? "bg-chess-accent/15 border-chess-accent" : "border-transparent hover:bg-chess-surface"}`}>
                    <span className="font-mono truncate">{move.move_number}{move.color === "white" ? "." : "..."} {move.san}</span>
                    <TierLabel tier={move.tier} />
                    <span className="font-mono tabular-nums text-chess-muted" title={t("review.qualityLoss")}>{move.quality_loss === null ? "—" : `${(move.quality_loss * 100).toFixed(1)}%`}</span>
                  </button>
                );
              })}
              {!moves.some((move) => filter === "all" || (filter === "unclassified" ? move.tier === null : move.tier === filter)) && <p className="p-4 text-xs text-chess-muted">{t("ga.noMoves")}</p>}
            </div>
          </div>
        </div>
      </div>

      <div className="pixel-frame bg-chess-surface/35 p-3 sm:p-4 overflow-x-auto">
        <h2 className="text-sm font-semibold mb-3">{t("review.summary")}</h2>
        <table className="w-full text-sm text-left">
          <thead><tr className="text-xs text-chess-muted border-b border-chess-border"><th className="pb-2">{t("review.grade")}</th><th className="pb-2 text-right">{t("ga.evalBarWhiteLabel")}</th><th className="pb-2 text-right">{t("ga.evalBarBlackLabel")}</th></tr></thead>
          <tbody className="divide-y divide-chess-border/40">
            {TIERS.map((tier) => <tr key={tier}><td className="py-1.5"><TierLabel tier={tier} /></td><td className="text-right tabular-nums">{data.white_analysis.tier_counts[tier]}</td><td className="text-right tabular-nums">{data.black_analysis.tier_counts[tier]}</td></tr>)}
            <tr><td className="py-1.5"><TierLabel tier={null} /></td><td className="text-right tabular-nums">{data.white_analysis.unclassified_moves}</td><td className="text-right tabular-nums">{data.black_analysis.unclassified_moves}</td></tr>
          </tbody>
        </table>
        <p className="mt-3 text-[11px] text-chess-muted">{t("review.metricNote")}</p>
      </div>
    </div>
  );
}
