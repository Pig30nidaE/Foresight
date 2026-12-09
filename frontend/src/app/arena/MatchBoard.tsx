"use client";

import { useMemo, useState } from "react";
import { Chessboard } from "react-chessboard";
import { validateVariation } from "./variations.mjs";
import styles from "./arena.module.css";

type Props = { fen: string; rootFen: string; lastMove?: string; pv?: string[] };

export default function MatchBoard({ fen, rootFen, lastMove, pv }: Props) {
  const line = useMemo(() => pv ? validateVariation(rootFen, pv) : [], [pv, rootFen]);
  const [step, setStep] = useState<number | null>(null);
  const index = step === null || !line.length ? null : Math.min(step, line.length);
  const shown = index === null ? fen : index === 0 ? rootFen : line[index - 1].fen;
  const move = index === null ? lastMove : index > 0 ? line[index - 1].uci : undefined;
  return <section aria-label="대국 보드" className={styles.board}>
    <h3>{index === null ? "실제 대국" : "엔진 예상 수순"}</h3>
    <Chessboard options={{
      position: shown,
      allowDragging: false,
      allowDrawingArrows: false,
      animationDurationInMs: 220,
      boardStyle: { width: "100%", aspectRatio: "1" },
      lightSquareStyle: { backgroundColor: "#e7dec6" },
      darkSquareStyle: { backgroundColor: "#879578" },
      squareStyles: move ? {
        [move.slice(0, 2)]: { backgroundColor: "#e5c477" },
        [move.slice(2, 4)]: { backgroundColor: "#a58946" },
      } : {},
    }} />
    {line.length > 0 && <div className={styles.engineControls}>{index === null
      ? <button type="button" onClick={() => setStep(0)}>엔진 예상 수순 보기</button>
      : <><span aria-live="polite">{index} / {line.length}수{index > 0 ? ` · ${line[index - 1].san}` : " · 착수 전"}</span>
        <button type="button" disabled={index === 0} onClick={() => setStep(index - 1)}>이전 수</button>
        <button type="button" disabled={index === line.length} onClick={() => setStep(index + 1)}>다음 수</button>
        <button type="button" onClick={() => setStep(null)}>실제 대국으로 돌아가기</button></>}
    </div>}
  </section>;
}
