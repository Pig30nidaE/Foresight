import { useEffect, useState } from "react";
import { Pause } from "lucide-react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { Diagram } from "./Diagram";
import { LabIcon } from "./LabIcon";
import { notation, numberLabel, text, trap } from "./practice";
import styles from "./home.module.css";

const alternative = notation("1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 dxe5 6. Qxg4");
const frames = {
  puzzles: trap.slice(9),
  analysis: [trap[9], ...alternative.slice(8)],
  lessons: trap.slice(7, 10),
};
const chapters = [
  text("상대 핀 읽기", "Read a relative pin"), text("퀸을 내주는 이유", "Offer the queen"), text("강제 수 찾기", "Find a forcing move"),
];
const questions = [
  text("나이트를 옮기면 어떤 체크가 생길까요?", "What check can the knight unlock?"),
  text("나이트와 비숍이 함께 f7을 노립니다.", "Knight and bishop both attack f7."),
  text("기물을 되잡기 전에 체크부터 계산하세요.", "Look for checks before recapturing."),
];

type Props = { type: keyof typeof frames; label: string };

export default function LabPreview({ type, label }: Props) {
  const { language } = useSettings();
  const ko = language === "ko";
  const [start, setStart] = useState<number | null>(null);
  const playing = start !== null;
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (start === null) return;
    const id = window.setInterval(() => {
      const next = Math.min(70, Math.round((performance.now() - start) / 100));
      setTick(next);
      if (next === 70) setStart(null);
    }, 100);
    return () => window.clearInterval(id);
  }, [start]);
  const moves = frames[type];
  const frame = Math.min(moves.length - 1, Math.floor(tick * moves.length / 70));
  const move = moves[frame];
  const action = playing ? (ko ? "일시 정지" : "Pause") : (ko ? "미리보기 재생" : "Play preview");
  return (
    <button type="button" className={styles.preview} aria-label={`${label} · ${action}`} onClick={() => {
      if (tick === 70) setTick(0);
      setStart(playing ? null : performance.now() - (tick === 70 ? 0 : tick * 100));
    }}>
      <span className={styles.stage}>
        <Diagram fen={move.after} last={move} pin={type === "lessons" && frame === 0} />
        <span className={styles.notes}>
          {type === "puzzles" && <>
            <span className={styles.rule}><b>{ko ? "데일리 퍼즐" : "Daily puzzle"}</b>1,465</span>
            <strong>{frame === 3 ? (ko ? "체크메이트" : "Checkmate") : (ko ? "퀸을 내준 이유" : "Offering the queen")}</strong>
            <span>{ko ? "흑 비숍이 d1에서 백의 퀸을 잡았습니다." : "Black took the white queen on d1."}</span>
            <span>{ko ? "두 수 안에 체크메이트해 보세요!" : "Deliver checkmate in two moves!"}</span>
            <span className={styles.rule}><b>{ko ? "진행 수순" : "Moves"}</b>{Math.ceil(frame / 2)} / 2</span>
            <span className={styles.move}>{frame === 0 ? "5." : frame === 3 ? "7." : "6."}<b>{["Nxe5", "Bxf7+", "Bxf7+", "Nd5#"][frame]}</b><b>{["Bxd1", "", "Ke7", ""][frame]}</b></span>
          </>}
          {type === "analysis" && <>
            <span className={styles.rule}><b>Stockfish 18</b>{ko ? "깊이" : "Depth"} 15</span>
            <span className={styles.variations}>
              <span><b>M2</b>Bxf7+ Ke7 Nd5#</span>
              <span><b>−2.09</b>Nxf7 Qf6 d4 Bh5</span>
              <span><b>−3.97</b>Bd5 dxe5 Bxb7 Bxc2</span>
            </span>
            <span className={styles.score}><b>{ko ? "기보" : "Line"}</b>{frame === 3 ? "6." : "5."} {frame === 0 || frame === 2 ? "Nxe5" : ""}<b>{move.san}</b></span>
          </>}
          {type === "lessons" && <>
            <span className={styles.rule}><b>Lesson / 03</b>{frame + 1} / 3</span>
            <strong>{ko ? "기물의 가치와 체크" : "Material and check"}</strong>
            <span>{questions[frame][language]}</span>
            <span className={styles.chapters}>{chapters.map((chapter, i) => <span key={i} data-active={frame === i || undefined}>
              {numberLabel(i + 1)}<b>{chapter[language]}</b>{i === frame && (ko ? "학습 중" : "Now")}
            </span>)}</span>
          </>}
        </span>
      </span>
      <span className={styles.player}>
        {playing ? <Pause size={18} /> : <LabIcon name="preview" />}
        <span><span style={{ width: `${tick / .7}%` }} /></span>
        <span>0:0{Math.ceil((70 - tick) / 10)}</span>
      </span>
    </button>
  );
}
