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

const LEFT = 52;
const RIGHT = 784;
const TOP = 18;
const BOTTOM = 182;
const MID = (TOP + BOTTOM) / 2;

// Mate(0) loses the sign during serialization; the white-perspective WDL
// retains which side is winning. An indeterminate score must not invent a side.
function mateDirection(point: Point): number | null {
  if (point.mate == null) return null;
  if (point.mate !== 0) return Math.sign(point.mate);
  if (!point.wdl || point.wdl.length < 3 || point.wdl[0] === point.wdl[2]) return null;
  return point.wdl[0] > point.wdl[2] ? 1 : -1;
}

function position(point: Point, limit: number): number | null {
  if (point.mate != null) {
    const direction = mateDirection(point);
    return direction == null ? null : MID - direction * (MID - TOP);
  }
  if (point.cp == null) return null;
  return MID - Math.max(-1, Math.min(1, point.cp / limit)) * (MID - TOP);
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

export default function EvaluationTrend({ points, selectedPly, onSelect }: Props) {
  const selectedIndex = points.findIndex((point) => point.ply === selectedPly);
  const currentIndex = selectedIndex < 0 ? points.length - 1 : selectedIndex;
  const current = points[currentIndex];
  const firstPly = points[0]?.ply ?? 0;
  const lastPly = points[points.length - 1]?.ply ?? 0;
  const x = (ply: number) => firstPly === lastPly ? (LEFT + RIGHT) / 2 : LEFT + (ply - firstPly) / (lastPly - firstPly) * (RIGHT - LEFT);
  const peak = points.reduce((max, p) => p.cp === null ? max : Math.max(max, Math.abs(p.cp)), 0);
  const limit = [100, 300, 500, 1000].find((cp) => peak <= cp) ?? 1000;
  const plotted = points.map((point) => ({ point, x: x(point.ply), y: position(point, limit) }));

  function selectAt(event: MouseEvent<SVGSVGElement>) {
    if (!points.length) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const svgX = (event.clientX - bounds.left) / bounds.width * 800;
    const nearest = plotted.reduce((best, item) => Math.abs(item.x - svgX) < Math.abs(best.x - svgX) ? item : best);
    onSelect(nearest.point.ply);
  }

  return (
    <section className={styles.trend} aria-labelledby="evaluation-trend-title">
      <div className={styles.heading}>
        <div>
          <h3 id="evaluation-trend-title">경기 평가 흐름</h3>
          <p>독립 체스 엔진의 백 기준 평가입니다. 모델의 사고 과정이 아닙니다.</p>
        </div>
        <div className={styles.legend} aria-label="그래프 범례">
          <span><i className={styles.finalKey} />최종</span>
          <span><i className={styles.previewKey} />미리보기</span>
          <span><i className={styles.mateKey} />메이트</span>
        </div>
      </div>
      {points.length === 0 ? (
        <p className={styles.empty}>아직 둔 수가 없습니다. 경기가 시작되면 엔진 평가가 표시됩니다.</p>
      ) : (
        <>
          <div className={styles.chart}>
            <div className={styles.scale} aria-hidden="true"><span>백 +{limit / 100}</span><span>0</span><span>흑 −{limit / 100}</span></div>
            <svg viewBox="0 0 800 210" preserveAspectRatio="none" role="img" aria-label="수순별 엔진 평가 그래프. 위쪽은 백 우세, 아래쪽은 흑 우세입니다. 그래프를 클릭하거나 아래 수순 선택으로 이동하세요." onClick={selectAt}>
              <rect x={LEFT} y={TOP} width={RIGHT - LEFT} height={MID - TOP} className={styles.whiteHalf} />
              <rect x={LEFT} y={MID} width={RIGHT - LEFT} height={BOTTOM - MID} className={styles.blackHalf} />
              {[TOP, MID, BOTTOM].map((y) => <line key={y} x1={LEFT} y1={y} x2={RIGHT} y2={y} className={y === MID ? styles.zero : styles.grid} />)}
              {plotted.slice(1).map((item, index) => {
                const previous = plotted[index];
                if (previous.y == null || item.y == null) return null;
                return <line key={`line-${item.point.ply}`} x1={previous.x} y1={previous.y} x2={item.x} y2={item.y} className={previous.point.stage === "preview" || item.point.stage === "preview" ? styles.previewLine : styles.finalLine} />;
              })}
              {selectedIndex >= 0 && <line x1={plotted[selectedIndex].x} y1={TOP} x2={plotted[selectedIndex].x} y2={BOTTOM} className={styles.cursor} />}
              {plotted.map(({ point, x: px, y }) => y == null ? null : point.mate != null ? (
                <rect key={point.ply} x={px - 4} y={y - 4} width="8" height="8" className={`${styles.mate} ${point.stage === "preview" ? styles.previewPoint : ""}`} />
              ) : (
                <circle key={point.ply} cx={px} cy={y} r={point.ply === selectedPly ? 5 : 3} className={point.stage === "preview" ? styles.previewPoint : styles.finalPoint} />
              ))}
            </svg>
          </div>
          <div className={styles.moveAxis} aria-hidden="true"><span>{points[0].notation}</span>{points.length > 1 && <span>{points[points.length - 1].notation}</span>}</div>
          <p className={styles.note}>±10을 넘는 평가는 가장자리에 표시됩니다. 빈 구간은 평가가 없는 수입니다.</p>
          <div className={styles.selection}>
            <label htmlFor="evaluation-trend-move">수순 선택</label>
            <input id="evaluation-trend-move" type="range" min="0" max={points.length - 1} value={currentIndex} onChange={(event) => onSelect(points[Number(event.target.value)].ply)} aria-valuetext={description(current)} />
            <output aria-live="polite">{description(current)}{selectedIndex < 0 ? " (최근 수)" : ""}</output>
          </div>
        </>
      )}
    </section>
  );
}
