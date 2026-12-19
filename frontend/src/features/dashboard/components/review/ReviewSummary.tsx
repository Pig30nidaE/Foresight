import { useMemo } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import type { AnalyzedMove, BothPlayersAnalysis, PlayerAnalysis } from "@/shared/types";
import { gradeColors, grades, notation, whiteShare, type Grade } from "./position";
import { PlayerColumns, TierLabel } from "./ReviewElements";
import styles from "./review.module.css";

function count(player: PlayerAnalysis, grade: Grade) {
  return grade === "unclassified" ? player.unclassified_moves : player.tier_counts[grade];
}

function percentage(amount: number, total: number) {
  if (!amount || !total) return "—";
  const percent = Math.round(amount / total * 100);
  return percent ? `${percent}%` : "<1%";
}

function AccuracyRing({ player }: { player: PlayerAnalysis }) {
  const { t } = useTranslation();
  const gradient = useMemo(() => {
    const segments = [];
    let angle = 0;
    for (const grade of grades) {
      const amount = count(player, grade);
      if (!amount) continue;
      const size = amount / player.total_moves * 360;
      const gap = size === 360 ? 0 : Math.min(1, size / 6);
      segments.push(`transparent ${angle}deg, ${gradeColors[grade]} ${angle + gap}deg ${angle + size - gap}deg, transparent ${angle + size}deg`);
      angle += size;
    }
    return segments.length ? `conic-gradient(${segments.join(", ")})` : "var(--color-chess-border)";
  }, [player]);
  return (
    <div className={styles.ring} style={{ background: gradient }}>
      <div>
        <strong>{player.accuracy === null ? "—" : `${player.accuracy.toFixed(1)}%`}</strong>
        <span><span className="sr-only">{player.username} </span>{t("ga.accuracy")}</span>
      </div>
    </div>
  );
}

// Break the filled region at missing or uncertain scores instead of drawing a draw or connecting across a gap.
function plot(moves: AnalyzedMove[]) {
  const points = moves.map((move, index) => {
    const share = move.uncertainty ? null : whiteShare(move.played, move.color);
    const x = moves.length > 1 ? 10 + index * 436 / (moves.length - 1) : 228;
    return { x, y: share === null ? null : 102 - 92 * share, share, move };
  });
  const ticks = [];
  const gaps = [];
  let region = "";
  let area = "";
  const step = Math.max(1, Math.ceil(moves.length / 14));
  for (const [i, { x, y, move }] of points.entries()) {
    const next = points[i + 1];
    if (points[i - 1]?.move.move_number !== move.move_number && (move.move_number - 1) % step === 0) {
      ticks.push({ x: next?.move.move_number === move.move_number ? (x + next.x) / 2 : x, n: move.move_number });
    }
    const left = i ? (points[i - 1].x + x) / 2 : 0;
    const right = next ? (next.x + x) / 2 : 456;
    if (y === null) {
      gaps.push({ x: left, width: right - left });
      continue;
    }
    if (!region) region = `M${left} 112 V${y}`;
    region += ` L${x} ${y}`;
    if (next?.y == null) {
      area += `${region} H${right} V112Z`;
      region = "";
    }
  }
  return { points, area, gaps, ticks };
}

interface SummaryProps {
  data: BothPlayersAnalysis;
  moves: AnalyzedMove[];
  index: number;
  onSelect: (index: number) => void;
  onFilter: (grade: Grade) => void;
}

function EvaluationGraph({ data, moves, index, onSelect }: Omit<SummaryProps, "onFilter">) {
  const { t, language } = useTranslation();
  const { points, area, gaps, ticks } = useMemo(() => plot(moves), [moves]);
  const point = points[index];
  const value = point?.share == null ? "—" : `${(point.share * 100).toFixed(1)}%`;
  const text = point ? `${notation(point.move)} · ${t("review.graph")} ${value}` : t("ga.noMoves");
  return (
    <section>
      <div className={styles.graphHeading}>
        <h3>{language === "en" ? "Evaluation" : "평가 흐름"}</h3>
        <div><i />{t("ga.evalBarWhiteLabel")}<i />{t("ga.evalBarBlackLabel")}</div>
        <span title={data.engine}>{data.engine}</span>
      </div>
      <div className={styles.graph} title={text}>
        <svg viewBox="0 0 456 112" preserveAspectRatio="none" role="img" aria-label={text}>
          <path d={area} fill="white" />
          {gaps.map(({ x, width }) => <rect key={x} x={x} width={width} height="112" fill="#8d8378" />)}
          <path d="M0 56H456" stroke="#bcada6" strokeDasharray="3 4" />
          {points.map(({ x, y, move }, i) => y !== null && (moves.length < 55 || points[i - 1]?.y == null || points[i + 1]?.y == null) && (
            <circle key={move.halfmove} cx={x} cy={y} r="4" stroke="#1c1c17" fill="white" strokeWidth="1.8" />
          ))}
          {point && <path d={`M${point.x} 0V112`} stroke="#873c2f" />}
          {point?.y != null && <circle cx={point.x} cy={point.y} r="7" stroke="#6d2417" fill="white" strokeWidth="2.5" />}
          {point?.y != null && <circle cx={point.x} cy={point.y} r="3" fill="#1c1c17" />}
        </svg>
        {!area && <span className={styles.missing}>—</span>}
        <input type="range" aria-label={t("review.graphNavigate")} aria-valuetext={text}
          min={0} max={Math.max(0, moves.length - 1)} value={index} disabled={moves.length < 2}
          onChange={(event) => onSelect(event.currentTarget.valueAsNumber)} />
        <output>{text}</output>
      </div>
      <div aria-hidden className={styles.axis}>
        {ticks.map(({ x, n }) => <span key={n} style={{ left: `${x / 456 * 100}%` }}>{n}</span>)}
      </div>
    </section>
  );
}

export default function ReviewSummary({ data, moves, index, onSelect, onFilter }: SummaryProps) {
  const { t } = useTranslation();
  const { white_analysis: white, black_analysis: black } = data;
  return (
    <>
      <PlayerColumns data={data} />
      <div className={styles.rings}><AccuracyRing player={white} /><AccuracyRing player={black} /></div>
      <section aria-label={t("review.summary")} className={styles.grades}>
        {grades.map((grade) => {
          const w = count(white, grade);
          const b = count(black, grade);
          if (grade === "unclassified" && !w && !b) return null;
          return (
            <button key={grade} type="button" onClick={() => onFilter(grade)} disabled={!w && !b} data-grade={grade}>
              <span>{percentage(w, white.total_moves)}</span>
              <strong><span className="sr-only">{t("ga.evalBarWhiteLabel")} </span>{w}</strong>
              <TierLabel tier={grade === "unclassified" ? null : grade} />
              <strong><span className="sr-only">{t("ga.evalBarBlackLabel")} </span>{b}</strong>
              <span>{percentage(b, black.total_moves)}</span>
            </button>
          );
        })}
      </section>
      <EvaluationGraph data={data} moves={moves} index={index} onSelect={onSelect} />
    </>
  );
}
