import { useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { missed, type Drills } from "./history";
import { Diagram } from "../Diagram";
import { LabIcon } from "../LabIcon";
import { usePractice } from "../PracticeProgress";
import { text } from "../practice";
import { byId, fromInput, labels, legalMate } from "./catalog";
import common from "../practice.module.css";
import styles from "./puzzles.module.css";

export function PuzzleBack() {
  const { language } = useSettings();
  const back = language === "ko" ? "퍼즐 홈" : "Puzzle home";
  return <Link className={common.iconLink} href="/lab/puzzles" title={back} aria-label={back}><LabIcon name="back" /></Link>;
}

export function PuzzleInput({ invalid }: { invalid: boolean }) {
  const params = useSearchParams();
  const router = useRouter();
  const [error, setError] = useState(invalid);
  const { language } = useSettings();
  const ko = language === "ko";
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const fen = String(data.get("fen")).trim();
    const solution = String(data.get("solution")).trim();
    if (!fromInput(fen, solution)) return setError(true);
    router.push(`/lab/puzzles?${new URLSearchParams({ fen, solution })}`);
  }
  return <section className={styles.tools}>
    <header className={styles.heading}><h1>{labels.custom[language]}</h1><PuzzleBack /></header>
    <form className={styles.form} onSubmit={submit}>
      <label>FEN<textarea name="fen" rows={3} defaultValue={params.get("fen") ?? ""} placeholder={legalMate.line[0].before} required spellCheck={false} /></label>
      <label>{ko ? "정답 수순 (UCI)" : "Solution (UCI)"}
        <textarea name="solution" rows={2} defaultValue={params.get("solution") ?? ""} placeholder="c4f7 e8e7 c3d5" required spellCheck={false} />
      </label>
      <p>{ko ? "첫 수부터 공백으로 구분하세요. 상대 수는 자동으로 진행됩니다. 승진은 e7e8q처럼 입력하세요." : "Enter moves separated by spaces. Opponent moves play automatically. Include the promotion piece, as in e7e8q."}</p>
      {error && <p className={common.error} role="alert">{ko ? "FEN과 수순을 확인하세요. 주어진 국면에서 가능한 수를 순서대로 입력해야 합니다 (최대 128수)." : "Check the FEN and the solution. Every move must be legal in sequence (up to 128 plies)."}</p>}
      <button className={common.action} type="submit">{ko ? "풀기" : "Start puzzle"}<LabIcon name="start" /></button>
    </form>
  </section>;
}

const results = {
  solved: text("정답", "Solved"), assisted: text("힌트 사용", "With hint"), miss: text("오답", "Missed"), revealed: text("풀이 확인", "Revealed"),
};

export function PuzzleHistory({ drills }: { drills: Drills }) {
  const { progress } = usePractice();
  const { language } = useSettings();
  const ko = language === "ko";
  const [page, setPage] = useState(0);
  const pageSize = 10;
  const attempts = progress.attempts.slice(page * pageSize, (page + 1) * pageSize);
  const missedCount = useMemo(() => missed(progress.attempts, drills).length, [progress.attempts, drills]);
  const dateFormat = useMemo(() => new Intl.DateTimeFormat(ko ? "ko-KR" : "en-US", {
    dateStyle: "medium", timeStyle: "short",
  }), [ko]);
  return <section className={styles.tools}>
    <header className={styles.heading}><h1>{labels.history[language]}</h1><PuzzleBack /></header>
    <div className={styles.toolbar}>
      <Link className={common.action} href="/lab/puzzles?mode=custom">+ {labels.custom[language]}</Link>
      {missedCount > 0 && <Link href="/lab/puzzles?mode=review">{labels.review[language]} ({missedCount})</Link>}
    </div>
    {!attempts.length && <p>{ko ? "저장된 풀이가 없습니다. 오늘의 퍼즐부터 시작해 보세요." : "No attempts yet. Start with today’s puzzle."}</p>}
    <ol className={styles.history}>
      {attempts.map(({ id, at, result }) => {
        const puzzle = byId(id, drills, progress);
        const date = new Date(at);
        const content = <>
          {puzzle && <span><Diagram fen={puzzle.line[0].before} black={puzzle.line[0].color === "b"} /></span>}
          <div><strong>{puzzle ? puzzle.title[language] : ko ? "더 이상 사용할 수 없는 국면" : "Position unavailable"}</strong>
            <time dateTime={date.toISOString()}>{dateFormat.format(date)}</time>
          </div>
          <b data-result={result}>{results[result][language]}</b>
        </>;
        return <li key={`${id}-${at}`}>{puzzle ? <Link href={`/lab/puzzles?mode=history&id=${encodeURIComponent(id)}`}>{content}</Link> : <div>{content}</div>}</li>;
      })}
    </ol>
    {progress.attempts.length > pageSize && <div className={styles.toolbar}>
      <button disabled={!page} onClick={() => setPage(page - 1)}>{ko ? "이전" : "Previous"}</button>
      <span>{page + 1} / {Math.ceil(progress.attempts.length / pageSize)}</span>
      <button disabled={(page + 1) * pageSize >= progress.attempts.length} onClick={() => setPage(page + 1)}>{ko ? "다음" : "Next"}</button>
    </div>}
    <footer className={styles.credits}>
      <p>{ko ? "이 기기에 저장된 풀이 기록입니다." : "Attempt history is stored on this device."}</p>
      <a href="https://database.lichess.org/#puzzles">Lichess puzzles · CC0</a><br />
      {ko ? "Lab 픽셀 아이콘 원작" : "Lab pixel icons adapted from"}: <a href="https://github.com/jdecked/twemoji">Twemoji © Twitter and other contributors</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
    </footer>
  </section>;
}
