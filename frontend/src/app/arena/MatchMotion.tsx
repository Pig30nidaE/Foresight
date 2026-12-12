"use client";

import { useState } from "react";
import { Crown } from "lucide-react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import styles from "./match-motion.module.css";

type Props = {
  phase: "intro" | "finish";
  white: string;
  black: string;
  whiteIcon: string;
  blackIcon: string;
  result?: string;
  interrupted: boolean;
  reasonLabel?: string;
  reducedMotion: boolean;
};

export default function MatchMotion({ phase: requested, white, black, whiteIcon, blackIcon, result, interrupted, reasonLabel, reducedMotion }: Props) {
  // A short game can finish while the two opening panels are still on screen.
  const [stage, setStage] = useState<"intro" | "waiting" | "done">(requested === "intro" ? "intro" : "waiting");
  if (stage === "done" || (stage === "waiting" && requested === "intro")) return null;
  const phase = stage === "intro" ? "intro" : "finish";
  const outcome = interrupted ? "stopped" : result === "1-0" ? "white" : result === "0-1" ? "black" : result === "1/2-1/2" ? "draw" : "undecided";
  const winner = outcome === "white" ? white : outcome === "black" ? black : undefined;
  const headline = outcome === "white" ? "백 승리" : outcome === "black" ? "흑 승리" : outcome === "draw" ? "무승부" : interrupted ? "대국 중단" : "대국 종료";
  const announcement = phase === "intro"
    ? `대국 시작: 흑 ${black}, 백 ${white}`
    : `${winner ? `${winner} ${headline}` : headline}${reasonLabel ? ` · ${reasonLabel}` : ""}`;

  return (
    <div
      key={phase}
      className={styles.overlay}
      data-match-motion={phase}
      data-outcome={phase === "finish" ? outcome : undefined}
      data-reduced-motion={reducedMotion ? "true" : "false"}
      role="status"
      aria-label={announcement}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget) setStage(phase === "intro" ? "waiting" : "done");
      }}
    >
      <div className={`${styles.panel} ${styles.black}`} data-motion-side="black" aria-hidden="true">
        <div className={styles.player}>
          <span className={styles.icon}><ModelIcon model={blackIcon} size={32} /></span>
          <span className={styles.playerText}><span className={styles.side}>BLACK</span><strong title={black}>{black}</strong></span>
        </div>
        {phase === "finish" && outcome === "black" && <Crown className={styles.winner} />}
      </div>
      <div className={`${styles.panel} ${styles.white}`} data-motion-side="white" aria-hidden="true">
        <div className={styles.player}>
          <span className={styles.icon}><ModelIcon model={whiteIcon} size={32} /></span>
          <span className={styles.playerText}><span className={styles.side}>WHITE</span><strong title={white}>{white}</strong></span>
        </div>
        {phase === "finish" && outcome === "white" && <Crown className={styles.winner} />}
      </div>
      <div className={styles.center} aria-hidden="true">
        {phase === "intro" ? <span className={styles.versus}>VS</span> : <>
          {result && result !== "*" && <span className={styles.finishKicker}>{result}</span>}
          <strong className={styles.headline}>{headline}</strong>
          {reasonLabel && <span className={styles.reason}>{reasonLabel}</span>}
        </>}
      </div>
    </div>
  );
}
