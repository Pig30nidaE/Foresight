import Image from "next/image";
import styles from "./lab.module.css";

const sizes = {
  lab: 26, puzzles: 19, analysis: 19, openings: 19, lessons: 19,
  "home-puzzles": 24, "home-analysis": 24, "home-openings": 24, "home-lessons": 24,
  book: 19, current: 18, complete: 18, calendar: 18, free: 36, timed: 36,
  phase: 22, tactics: 22, mate: 22,
  target: 22, bookmark: 20, related: 18, replay: 22, "retry-action": 22,
  "analysis-link": 20, back: 20, hint: 20, solution: 20, list: 20, history: 20,
  retry: 16, chevron: 16, arrow: 20, start: 22, open: 12.5, next: 22, play: 20, preview: 18.5185,
};

export function LabIcon({ name }: { name: keyof typeof sizes }) {
  const size = sizes[name];
  return <Image className={styles.icon} src={`/chess/lab/${name}.svg`} alt="" width={Math.round(size)} height={Math.round(size)}
    style={Number.isInteger(size) ? undefined : { width: size, height: size }} unoptimized />;
}
