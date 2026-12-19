import { memo, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import type { Move } from "chess.js";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { fromFen } from "../analysis/game";
import { lessons } from "../lessons/course";
import { LabIcon } from "../LabIcon";
import { AnalysisLink, PracticeBoard } from "../PracticeBoard";
import { usePractice } from "../PracticeProgress";
import type { Attempt, Progress, TimedRun } from "../practiceState";
import { numberLabel } from "../practice";
import { useExercise, type ExerciseProgress } from "../useExercise";
import { byId, labels, legalMate, playableRun, startTimed, type Mode, type Puzzle } from "./catalog";
import { noDrills } from "./history";
import { PuzzleBack } from "./PuzzleTools";
import styles from "./round.module.css";
import common from "../practice.module.css";

const SaveStudy = dynamic(() => import("../analysis/SaveStudy"));

function record(progress: Progress, puzzle: Puzzle, result: Attempt["result"], timed?: TimedRun): Progress {
  if (timed && (progress.timed?.deadline !== timed.deadline || progress.timed.cursor !== timed.cursor)) {
    return progress; // Another tab already advanced or restarted the run.
  }
  const attempt: Attempt = { id: puzzle.id, at: Date.now(), result };
  const next = { ...progress, attempts: [attempt, ...progress.attempts] };
  if (puzzle.id.startsWith("custom:") && !progress.custom[puzzle.id]) {
    const custom = { fen: puzzle.line[0].before, solution: puzzle.line.map(m => m.lan).join(" ") };
    next.custom = { ...progress.custom, [puzzle.id]: custom };
  }
  if (timed) {
    const score = timed.score + Number(result === "solved");
    next.timed = { ...timed, cursor: timed.cursor + 1, score, lastResult: result };
    next.best = Math.max(score, progress.best);
  }
  const id = puzzle.assignment;
  if (id && (result === "solved" || result === "assisted")) {
    const step = lessons[id - 1].steps.length - 1;
    const done = progress.lessons[id]?.done ?? [];
    next.lastLesson = id;
    next.lessons = { ...progress.lessons, [id]: { step, done: done.includes(step) ? done : [...done, step] } };
  }
  return next;
}

function Notation({ puzzle, exercise }: { puzzle: Puzzle; exercise: ExerciseProgress }) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { played, solved, revealed, reviewPly, setReviewPly } = exercise;
  const total = Math.ceil(puzzle.line.length / 2);
  const review = solved || revealed;
  const rows: { number: string; w?: Move; b?: Move }[] = [];
  for (const move of [...puzzle.lead, ...played]) {
    const number = move.before.split(" ")[5];
    if (rows.at(-1)?.number !== number) rows.push({ number });
    rows[rows.length - 1][move.color] = move;
  }
  function cell(move?: Move) {
    if (!move) return <span />;
    const ply = played.indexOf(move) + 1;
    if (!review || !ply) return <span>{move.san}</span>;
    return <button onClick={() => setReviewPly(ply)} aria-current={(reviewPly ?? played.length) === ply ? "step" : undefined}>{move.san}</button>;
  }
  return <div className={styles.notation}>
    <div className={styles.notationHeader}>
      <h2>{ko ? "진행 수순" : "Moves"}</h2>
      {review && <button onClick={() => setReviewPly(0)}>{ko ? "시작 국면" : "Start"}</button>}
      <span>{solved ? total : Math.ceil(played.length / 2)} / {total}</span>
    </div>
    <div className={styles.scoresheet}>
      {rows.map(row => <div key={row.number}><span>{row.number}.</span>{cell(row.w)}{cell(row.b)}</div>)}
    </div>
  </div>;
}

function Feedback({ puzzle, exercise }: { puzzle: Puzzle; exercise: ExerciseProgress }) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { mistake, expected, hint, waiting, solved, revealed, assisted } = exercise;
  let line: string | undefined;
  if (mistake) line = ko ? `오답 · ${mistake.san}` : `Try again · ${mistake.san}`;
  else if (revealed) line = ko ? "풀이를 확인했습니다. 다시 풀어보세요." : "Solution revealed. Try it on your own now.";
  else if (solved) line = assisted ? (ko ? "힌트와 함께 풀었습니다." : "Solved with a hint.") : (ko ? "정답입니다!" : "Correct!");
  else if (waiting) line = ko ? "좋아요. 상대의 응수입니다." : "Good move. Your opponent replies…";
  else if (hint) {
    if (puzzle.id === legalMate.id && !exercise.played.length) line = ko ? "f7을 지키는 기물은 킹뿐입니다." : "Only the king protects f7.";
    else line = ko ? `${expected.from}의 기물을 움직여 보세요.` : `Look at the piece on ${expected.from}.`;
  }
  return <div className={mistake ? common.error : common.feedback} role="status">{line}</div>;
}

type RoundProps = {
  puzzle: Puzzle;
  mode: Mode;
  count: number;
  index: number;
  onNext?: () => void;
  timed?: TimedRun;
};

export function PuzzleRound({ puzzle, mode, count, index, onNext, timed }: RoundProps) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { save } = usePractice();
  const [saving, setSaving] = useState(false);
  const finish = (result: Attempt["result"]) => {
    if (timed && Date.now() >= timed.deadline) return;
    save(progress => record(progress, puzzle, result, timed));
  };
  const exercise = useExercise(puzzle.line, finish);
  const { current, fen, played, solved, revealed, mistake, hint, active, waiting, expected } = exercise;
  const finished = solved || revealed;
  const last = played.at(-1);
  const mate = finished && last?.san.endsWith("#") ? last : null;
  const black = puzzle.line[0].color === "b";
  const turn = fen.split(" ")[1] === "b" ? (ko ? "흑 차례" : "Black to move") : (ko ? "백 차례" : "White to move");
  const status = mate && (exercise.reviewPly ?? played.length) === played.length
    ? (mate.color === "b" ? (ko ? "흑 승리" : "Black wins") : (ko ? "백 승리" : "White wins")) : turn;
  const mainTitle = mate ? (ko ? "체크메이트" : "Checkmate") : puzzle.title[language];
  const hintLabel = hint ? (ko ? "힌트 닫기" : "Close hint") : (ko ? "힌트 보기" : "Show hint");
  const showLabel = ko ? "풀이 보기" : "Show solution";
  const saveLabel = ko ? "이 국면을 연구로 저장" : "Save this position as a study";
  const retryLabel = finished ? (ko ? "다시 풀기" : "Play again") : (ko ? "다시 시도" : "Retry");
  const nextLabel = onNext ? (ko ? "다음 퍼즐" : "Next puzzle") : (ko ? "다음 퍼즐 찾기" : "Find another puzzle");
  const modeLabel = mode === "custom" ? puzzle.phase[language] : labels[mode][language];
  const lesson = puzzle.lesson && lessons[puzzle.lesson - 1];
  return <div className={`${common.workspace} ${styles.workspace}`}>
    <section>
      <div className={common.above}>
        <div><strong>{puzzle.phase[language]}</strong><span>　/　{puzzle.topic[language]}</span></div>
        {puzzle.rating && <span>{ko ? "레이팅" : "Rating"}<b>{puzzle.rating.toLocaleString("en-US")}</b></span>}
      </div>
      <PracticeBoard fen={fen} black={black} last={current ?? puzzle.lead.at(-1)} wrong={!!mistake} hint={hint} expected={expected} onMove={active ? exercise.play : undefined} />
      <div className={common.below}><span>{status}</span>{!timed && <AnalysisLink fen={fen} />}</div>
    </section>
    <article className={`${common.panel} ${styles.panel}`}>
      <div className={styles.problem}>
        <div className={common.heading}><span>{modeLabel}{count > 1 && !timed && ` · ${index + 1} / ${count}`}</span><PuzzleBack /></div>
        <h1>{mainTitle}</h1>
        <div>
          <p className={common.muted}>{mate && puzzle.id === legalMate.id
            ? (ko ? "비숍이 흑 킹을 끌어냈고 나이트가 퇴로를 막았습니다." : "The bishop drew the king out and the knight closed the escape route.")
            : puzzle.note[language]}</p>
          {!finished && <p>{puzzle.goal[language]}</p>}
        </div>
      </div>
      <Notation puzzle={puzzle} exercise={exercise} />
      <Feedback puzzle={puzzle} exercise={exercise} />
      {finished && lesson && <Link className={styles.related} href={`/lab/lessons/${puzzle.lesson}`}><LabIcon name="related" />{lesson.title[language]}</Link>}
      <div className={styles.controls}>
        {timed ? <button className={common.iconButton} disabled={waiting} onClick={() => finish("miss")}>{ko ? "건너뛰기" : "Skip"}</button> : <>
          {!finished && !mistake && <button className={common.iconButton} disabled={!active} aria-label={hintLabel} title={hintLabel} aria-pressed={!!hint} onClick={exercise.showHint}><LabIcon name="hint" /></button>}
          {(finished || mistake) && <button className={finished ? common.iconButton : common.action} aria-label={retryLabel} title={retryLabel} onClick={exercise.retry}><LabIcon name={finished ? "replay" : "retry-action"} /></button>}
          {!finished && <button className={common.iconButton} disabled={waiting} aria-label={showLabel} title={showLabel} onClick={exercise.reveal}><LabIcon name="solution" /></button>}
          {finished && <>
            <Link className={common.iconButton} href="/lab/puzzles?mode=history" aria-label={labels.history[language]} title={labels.history[language]}><LabIcon name="history" /></Link>
            <button className={common.iconButton} aria-label={saveLabel} title={saveLabel} onClick={() => setSaving(true)}><LabIcon name="bookmark" /></button>
            {onNext ? <button className={common.action} aria-label={nextLabel} title={nextLabel} onClick={onNext}><LabIcon name="next" /></button>
              : <Link className={common.action} href="/lab/puzzles" aria-label={nextLabel} title={nextLabel}><LabIcon name="next" /></Link>}
          </>}
        </>}
      </div>
    </article>
    {saving && <SaveStudy game={fromFen(fen)} title={puzzle.title[language]} onClose={() => setSaving(false)} />}
  </div>;
}

const TimedPuzzle = memo(function TimedPuzzle({ run }: { run: TimedRun }) {
  const { progress } = usePractice();
  const id = run.ids[run.cursor];
  const puzzle = useMemo(() => byId(id, noDrills, progress)!, [id, progress]);
  return <PuzzleRound key={id} puzzle={puzzle} mode="timed" count={run.ids.length} index={run.cursor} timed={run} />;
});

export function TimeAttack() {
  const { progress, save } = usePractice();
  const stored = useMemo(() => playableRun(progress.timed), [progress.timed]);
  const [initial] = useState(() => stored && stored.deadline > Date.now() ? stored : startTimed());
  const run = stored && stored.deadline >= initial.deadline ? stored : initial;
  useEffect(() => {
    if (stored !== run) save(state => {
      const latest = playableRun(state.timed);
      return latest && latest.deadline >= run.deadline ? state : { ...state, timed: run };
    });
  }, [stored, run, save]);

  // A finished tab has stopped ticking. A run started elsewhere needs its
  // own clock and board, even if the shuffle starts with the same puzzle.
  return <TimedSession key={run.deadline} run={run} />;
}

function TimedSession({ run }: { run: TimedRun }) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { progress, save } = usePractice();
  const [now, setNow] = useState(() => Date.now());
  const remaining = Math.max(0, Math.ceil((run.deadline - now) / 1000));
  const done = remaining === 0 || run.cursor >= run.ids.length;
  useEffect(() => {
    if (done) return;
    const untilNextSecond = run.deadline - now - (remaining - 1) * 1000;
    const timeout = window.setTimeout(() => setNow(Date.now()), untilNextSecond);
    return () => window.clearTimeout(timeout);
  }, [done, run.deadline, remaining, now]);
  function restart() {
    save(state => state.timed?.deadline === run.deadline ? { ...state, timed: startTimed() } : state);
  }
  return <>
    <header className={styles.clock}>
      <strong>{labels.timed[language]}</strong>
      {!done && run.lastResult && <span role="status">{run.lastResult === "solved" ? (ko ? "정답!" : "Correct!") : (ko ? "오답" : "Missed")}</span>}
      <span>{ko ? "정답" : "Score"} {run.score} / {run.cursor}</span>
      <b role="timer">{Math.floor(remaining / 60)}:{numberLabel(remaining % 60)}</b>
    </header>
    {done ? <section className={styles.summary}>
      <h1>{ko ? "타임어택 결과" : "Time attack results"}</h1>
      <p>{ko ? `${run.cursor}문제 중 ${run.score}문제 정답 · 최고 ${progress.best}문제` : `${run.score} of ${run.cursor} correct · Best: ${progress.best}`}</p>
      <button onClick={restart} className={common.action}>{ko ? "다시 도전" : "Play again"}</button>
      <Link href="/lab/puzzles?mode=history">{labels.history[language]}</Link><PuzzleBack />
    </section> : <TimedPuzzle run={run} />}
  </>;
}
