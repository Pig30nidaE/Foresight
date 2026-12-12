"use client";

import type { MouseEvent } from "react";
import styles from "./EvaluationTrend.module.css";

type Point = {
  ply: number;
  notation: string;
  san: string;
  stage: "preview" | "final" | null;
  cp: number | null;
  mate: number | null;
  wdl: number[] | null;
};

type Props = {
  points: Point[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
};

const WIDTH = 1000;
const HEIGHT = 78;
const MID = HEIGHT / 2;

// Mate(0) loses its sign during serialization; WDL retains the winner.
function mateDirection(point: Point): number | null {
  if (point.mate == null) return null;
  if (point.mate !== 0) return Math.sign(point.mate);
  if (!point.wdl || point.wdl.length < 3 || point.wdl[0] === point.wdl[2]) return null;
  return point.wdl[0] > point.wdl[2] ? 1 : -1;
}

function position(point: Point): number | null {
  if (point.mate != null) {
    const direction = mateDirection(point);
    return direction == null ? null : MID - direction * MID;
  }
  if (point.cp == null) return null;
  return MID - Math.max(-1, Math.min(1, point.cp / 1000)) * MID;
}

function description(point: Point): string {
  const stage = point.stage === "final" ? "최종" : point.stage === "preview" ? "미리보기" : "분석 없음";
  let score = "평가 없음";
  if (point.mate != null) {
    const direction = mateDirection(point);
    score = direction == null ? `메이트 ${point.mate} (승자 판별 불가)` : `${direction > 0 ? "백" : "흑"} 메이트 ${Math.abs(point.mate)}`;
  } else if (point.cp != null) {
    score = `백 기준 ${point.cp > 0 ? "+" : ""}${(point.cp / 100).toFixed(2)}`;
  }
  return `${point.notation} ${point.san} · ${stage} · ${score}`;
}

type Sample = { point: Point; x: number; y: number | null };
type KnownSample = Sample & { y: number };

function line(samples: KnownSample[]): string {
  return samples.map((sample, index) => `${index ? "L" : "M"}${sample.x} ${sample.y}`).join(" ");
}

export default function EvaluationTrend({ points, selectedPly, onSelect }: Props) {
  const selectedIndex = points.findIndex((point) => point.ply === selectedPly);
  const currentIndex = Math.max(0, selectedIndex);
  const firstPly = points[0]?.ply ?? 0;
  const lastPly = points[points.length - 1]?.ply ?? 0;
  const x = (ply: number) => firstPly === lastPly ? WIDTH / 2 : (ply - firstPly) / (lastPly - firstPly) * WIDTH;
  const plotted: Sample[] = points.map((point) => ({ point, x: x(point.ply), y: position(point) }));
  const runs: KnownSample[][] = [];
  let run: KnownSample[] = [];
  for (const sample of plotted) {
    if (sample.y == null) {
      if (run.length) runs.push(run);
      run = [];
    } else {
      run.push(sample as KnownSample);
    }
  }
  if (run.length) runs.push(run);

  // Keep adjacent segments of the same kind in one path for continuous joins.
  const contours: { samples: KnownSample[]; preview: boolean }[] = [];
  for (const samples of runs) {
    for (let i = 1; i < samples.length; i++) {
      const preview = samples[i - 1].point.stage === "preview" || samples[i].point.stage === "preview";
      const previous = contours[contours.length - 1];
      if (i > 1 && previous.preview === preview) previous.samples.push(samples[i]);
      else contours.push({ samples: [samples[i - 1], samples[i]], preview });
    }
  }

  const marker = plotted[selectedIndex];
  const tickCount = Math.min(5, points.length);
  const ticks = Array.from({ length: tickCount }, (_, i) => points[tickCount === 1 ? 0 : Math.round(i * (points.length - 1) / (tickCount - 1))])
    .map((point) => ({ position: x(point.ply) / WIDTH * 100, label: `${parseInt(point.notation, 10)}수` }))
    .filter((point, index, candidates) => index === 0 || point.label !== candidates[index - 1].label);

  function selectAt(event: MouseEvent<SVGSVGElement>) {
    if (!plotted.length) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const svgX = (event.clientX - bounds.left) / bounds.width * WIDTH;
    const nearest = plotted.reduce((best, item) => Math.abs(item.x - svgX) < Math.abs(best.x - svgX) ? item : best);
    onSelect(nearest.point.ply);
  }

  return (
    <section className={styles.trend} aria-label="경기 평가 흐름">
      <div className={styles.plot}>
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" role="img" aria-label="수순별 백 기준 엔진 평가. 선이 위로 갈수록 백 우세이며 밝은 영역이 넓어집니다. 선이 아래로 갈수록 흑 우세이며 어두운 영역이 넓어집니다. 그래프 범위는 −10부터 +10까지이며 빈 구간은 평가가 없는 수입니다." onClick={selectAt}>
          {runs.filter((samples) => samples.length > 1).map((samples, index) => {
            const path = line(samples);
            const first = samples[0].x;
            const last = samples[samples.length - 1].x;
            return <g key={index}>
              <path d={`${path} L${last} 0 L${first} 0 Z`} className={styles.blackArea} />
              <path d={`${path} L${last} ${HEIGHT} L${first} ${HEIGHT} Z`} className={styles.whiteArea} />
            </g>;
          })}
          {[0, MID, HEIGHT].map((y) => <line key={y} x1="0" y1={y} x2={WIDTH} y2={y} className={y === MID ? styles.zero : styles.grid} />)}
          {contours.map((contour, index) => <path key={index} d={line(contour.samples)} className={contour.preview ? styles.previewLine : styles.finalLine} />)}
        </svg>
        {marker?.y != null && <span aria-hidden="true" className={styles.marker} style={{ left: `${marker.x / WIDTH * 100}%`, top: `${marker.y / HEIGHT * 100}%` }} />}
      </div>
      <div className={styles.moveAxis} aria-hidden="true">
        {ticks.map(({ position, label }) => <span key={label} style={{
          left: `${position}%`, transform: position === 0 ? "none" : position === 100 ? "translateX(-100%)" : "translateX(-50%)",
        }}>{label}</span>)}
      </div>
      {points.length > 0 && <input className={styles.selection} type="range" min="0" max={points.length - 1} value={currentIndex} onChange={(event) => onSelect(points[Number(event.target.value)].ply)} aria-label="평가 그래프 수순 선택" aria-valuetext={description(points[currentIndex])} />}
    </section>
  );
}
