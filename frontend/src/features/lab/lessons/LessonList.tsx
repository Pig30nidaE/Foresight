"use client";

import Image from "next/image";
import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { PracticeProgress, usePractice } from "../PracticeProgress";
import { numberLabel, text } from "../practice";
import { LabIcon } from "../LabIcon";
import { Diagram } from "../Diagram";
import { lessons } from "./course";
import styles from "./lessons.module.css";

const levels = [text("입문", "Intro"), text("초급", "Beginner"), text("중급", "Intermediate")];

function CourseIndex() {
  const { language } = useSettings();
  const ko = language === "ko";
  const { progress } = usePractice();
  const counts = lessons.map((_, index) => progress.lessons[index + 1]?.done.length ?? 0);
  const complete = lessons.map((lesson, index) => counts[index] === lesson.steps.length);
  const total = complete.filter(Boolean).length;
  const current = progress.lastLesson;
  const lesson = lessons[current - 1];
  const index = progress.lessons[current]?.step ?? 0;
  const chapter = lesson.steps[index];
  const href = `/lab/lessons/${current}`;
  return <div className={styles.index}>
    <section>
      <header className={styles.indexHeading}>
        <h1>{ko ? "레슨 목록" : "Lessons"}</h1>
        <Link href={href}><LabIcon name="book" />{complete[current - 1] ? (ko ? "다시 학습" : "Review") : (ko ? "이어서 학습" : "Continue")}</Link>
      </header>
      <Link className={styles.resume} href={href}>
        <div className={styles.diagram}><Diagram fen={chapter.line[0].before} coordinates pin={current === 3 && index === 0} /></div>
        <div><h2>{lesson.title[language]}</h2><p>{ko ? "다음 단계" : "Next step"} / {chapter.name[language]}</p></div>
        <div className={styles.footer}>{counts[current - 1]} / {lesson.steps.length}<span><LabIcon name="play" /></span></div>
      </Link>
    </section>
    <section>
      <header className={styles.indexHeading}>
        <h2>{ko ? "전술 기초" : "Tactics fundamentals"}</h2>
        <p>{ko ? `${lessons.length}개 중 ${total}개 완료` : `${total} of ${lessons.length} complete`}</p>
      </header>
      <div className={styles.grid}>
        {lessons.map(({ title, minutes, steps }, i) => {
          const active = current === i + 1;
          return <Link key={i} className={styles.card} href={`/lab/lessons/${i + 1}`} data-current={active || undefined}>
            <div className={styles.cover} aria-hidden="true">
              {numberLabel(i + 1)}
              <Image alt="" unoptimized src={`/chess/lab/lesson-${i + 1}.png`} width={80} height={72} />
            </div>
            <div className={styles.details}>
              <p>{levels[Math.floor(i / 2)][language]}　·　{minutes}{ko ? "분" : " min"}</p>
              <h3>{title[language]}</h3>
              <div>{counts[i]} / {steps.length}{complete[i] ? <LabIcon name="complete" /> : active && <LabIcon name="current" />}</div>
            </div>
          </Link>;
        })}
      </div>
    </section>
  </div>;
}

export default function LessonList() {
  return <PracticeProgress><CourseIndex /></PracticeProgress>;
}
