"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { LabIcon } from "../LabIcon";
import { PracticeProgress, usePractice } from "../PracticeProgress";
import { AnalysisLink, PracticeBoard } from "../PracticeBoard";
import { moveLabel, numberLabel } from "../practice";
import { useExercise } from "../useExercise";
import common from "../practice.module.css";
import { lessons } from "./course";
import styles from "./lessons.module.css";

function Chapter({ id, index }: { id: number; index: number }) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { progress, save } = usePractice();
  const lesson = lessons[id - 1];
  const { steps } = lesson;
  const chapter = steps[index];
  const final = index === steps.length - 1;
  const done = progress.lessons[id]?.done ?? [];
  function navigate(to: number, credit = false) {
    save(state => {
      const saved = state.lessons[id]?.done ?? [];
      const completed = credit && !saved.includes(index) ? [...saved, index] : saved;
      return { ...state, lastLesson: id, lessons: { ...state.lessons, [id]: { step: to, done: completed } } };
    });
  }
  const exercise = useExercise(chapter.line, result => {
    if (result === "solved" || result === "assisted") navigate(index, true);
  });
  const last = exercise.current ?? chapter.last;
  const white = exercise.fen.split(" ")[1] === "w";
  const jump = ko ? "레슨 목록" : "Lesson list";
  const next = exercise.solved || exercise.revealed ? (ko ? "다음 단계" : "Next step") : (ko ? `${moveLabel(chapter.line[0])} 보기` : `Show ${moveLabel(chapter.line[0])}`);
  function advance() {
    const continuesLine = chapter.line.at(-1)?.after === steps[index + 1].line[0].before;
    if (exercise.active && !continuesLine) exercise.reveal();
    else navigate(index + 1, true);
  }
  const tryIt = ko ? "직접 풀기" : "Try the puzzle";
  const retry = ko ? "다시 시도" : "Try again";
  return <div className={common.workspace}>
    <section>
      <div className={common.above}><strong>{exercise.solved ? (ko ? "정답" : "Correct") : white ? (ko ? "백 차례" : "White to move") : (ko ? "흑 차례" : "Black to move")}</strong>
        <small>{ko ? `전술 기초 / ${lesson.minutes}분` : `Tactics / ${lesson.minutes} min`}</small>
      </div>
      <PracticeBoard fen={exercise.fen} last={last} black={false} pin={id === 3 && index === 0 && !exercise.current}
        wrong={!!exercise.mistake} onMove={exercise.active ? exercise.play : undefined} />
      <div className={common.below}><span>{last && moveLabel(last)}</span><AnalysisLink fen={exercise.fen} /></div>
    </section>
    <article className={`${common.panel} ${styles.reader}`}>
      <header>
        <div className={common.heading}>
          <b>Lesson / {numberLabel(id)}</b>
          <Link className={common.iconLink} href="/lab/lessons" aria-label={jump} title={jump}><LabIcon name="list" /></Link>
        </div>
        <h1>{lesson.title[language]}</h1>
        <div className={styles.segments}>{steps.map((s, i) => <span key={i} data-active={i === index || done.includes(i) || undefined} />)}</div>
      </header>
      <section className={styles.copy} aria-live="polite">
        <h2>{chapter.name[language]}</h2>
        <p className={common.muted}>{chapter.note[language]}</p>
        <p>{chapter.goal[language]}</p>
        {exercise.mistake && <p className={common.error}>{ko ? `${exercise.mistake.san} 대신 이번 단계의 목표에 맞는 수를 두세요.` : `Try another move instead of ${exercise.mistake.san}. Follow the goal above.`}</p>}
        {(exercise.solved || exercise.revealed) && <p className={common.feedback}>
          {exercise.solved ? (ko ? "정답입니다!" : "Correct!") : (ko ? "풀이" : "Solution")} · {exercise.played.map(m => m.san).join(" ")}
        </p>}
      </section>
      <div className={styles.advance}>
        <span>{index + 1} / {steps.length}</span>
        {exercise.mistake ? <button className={common.action} aria-label={retry} title={retry} onClick={exercise.retry}><LabIcon name="retry-action" /></button>
          : final ? exercise.solved ? <Link className={common.action} href="/lab/lessons">{jump}</Link>
            : <Link className={common.action} href={`/lab/puzzles?mode=lesson&id=${id}`} title={tryIt} aria-label={tryIt}><LabIcon name="target" /></Link>
          : <button className={common.action} title={next} aria-label={next} disabled={exercise.waiting} onClick={advance}><LabIcon name="next" /></button>}
      </div>
      <ol className={styles.toc}>
        {steps.map((step, i) => <li key={i}>
          <button aria-current={index === i ? "step" : undefined} onClick={() => index === i ? exercise.retry() : navigate(i)}>
            <span>{numberLabel(i + 1)}</span><b>{step.name[language]}</b>
            {done.includes(i) ? <LabIcon name="complete" /> : index === i && <span>{ko ? "학습 중" : "Now"}</span>}
          </button>
        </li>)}
      </ol>
    </article>
  </div>;
}

function Reader({ id }: { id: number }) {
  const { progress, save } = usePractice();
  const index = progress.lessons[id]?.step ?? 0;
  useEffect(() => {
    save(state => state.lastLesson === id ? state : { ...state, lastLesson: id });
  }, [id, save]);
  return <Chapter key={index} id={id} index={index} />;
}

export default function LessonReader({ id }: { id: number }) {
  return <PracticeProgress><Reader id={id} /></PracticeProgress>;
}
