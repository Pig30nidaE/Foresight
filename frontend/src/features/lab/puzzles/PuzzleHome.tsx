import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import type { ReportDrill } from "@/features/user-profile/types";
import { Diagram } from "../Diagram";
import { LabIcon } from "../LabIcon";
import { usePractice } from "../PracticeProgress";
import { text } from "../practice";
import { byId, catalog, daily, labels, legalMate, levels, missed, topics, type Topic } from "./catalog";
import common from "../practice.module.css";
import styles from "./puzzles.module.css";

const groups = [
  { icon: "phase", label: text("대국 단계", "Game phase"), options: ["opening", "middlegame", "endgame"] },
  { icon: "tactics", label: text("전술", "Tactics"), options: ["fork", "pin", "attraction"] },
  { icon: "mate", label: text("메이트", "Checkmate"), options: ["mateIn1", "mateIn2", "backRankMate"] },
] as const;

function Themes() {
  const { language } = useSettings();
  const [level, setLevel] = useState(0);
  return <section>
    <header className={styles.heading}>
      <h2>{language === "ko" ? "테마별 연습" : "Practice by theme"}</h2>
      <div className={styles.levels}>
        {levels.map((label, i) => <button key={i} aria-pressed={i === level} onClick={() => setLevel(i)}>{label[language]}</button>)}
      </div>
    </header>
    <div className={styles.columns}>
      {groups.map(({ icon, label, options }) => <section className={styles.theme} key={icon}>
        <h3><LabIcon name={icon} />{label[language]}</h3>
        {options.map(topic => <Link key={topic} href={`/lab/puzzles?mode=free&theme=${topic}&level=${level}`}>
          {topics[topic][language]}<LabIcon name="chevron" />
        </Link>)}
      </section>)}
    </div>
  </section>;
}

type Props = { drills: ReportDrill[]; drillStatus: "pending" | "error" | "success" | "guest" };

export default function PuzzleHome({ drills, drillStatus }: Props) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { progress } = usePractice();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const midnight = new Date(now);
    midnight.setHours(24, 0, 0, 0);
    const timer = window.setTimeout(() => setNow(new Date()), midnight.getTime() - Date.now());
    return () => window.clearTimeout(timer);
  }, [now]);
  const today = useMemo(() => daily(now), [now]);
  const monday = new Date(now);
  monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
  monday.setHours(0, 0, 0, 0);
  const thisWeek = progress.attempts.filter(entry => entry.at >= monday.getTime());
  const correct = thisWeek.filter(entry => entry.result === "solved").length;
  const todayDone = thisWeek.some(entry => entry.id === today.id && entry.result === "solved" && new Date(entry.at).toDateString() === now.toDateString());
  const review = missed(progress, drills);
  const firstMiss = review.length ? byId(review[0], drills, progress) : null;
  const seed = catalog.find(seed => seed.id === firstMiss?.id);
  const recommended = seed?.themes[1] && firstMiss ? firstMiss : legalMate;
  const topic = (seed?.themes[1] ?? "attraction") as Topic;
  const week = ko ? `${thisWeek.length}문제 중 ${correct}문제 정답` : `${correct} of ${thisWeek.length} correct`;
  const count = (n: number) => ko ? `${n}문제` : `${n} ${n === 1 ? "puzzle" : "puzzles"}`;
  const mine = {
    guest: ko ? "로그인 후 연습" : "Sign in to practice",
    pending: ko ? "불러오는 중…" : "Loading…",
    success: count(drills.length),
    error: ko ? "다시 불러오기" : "Try again",
  }[drillStatus];
  const timedActive = progress.timed && progress.timed.deadline > now.getTime() && progress.timed.cursor < progress.timed.ids.length;
  const training = [
    { label: ko ? "놓친 수" : "Missed moves", title: labels.mine[language], detail: mine, href: "mode=mine", fen: drills[0]?.fen, icon: "arrow" },
    { label: ko ? "추천 테마" : "Recommended", title: topics[topic][language], detail: `${ko ? "레이팅" : "Rating"} ${recommended.rating?.toLocaleString("en-US")}`, href: `mode=free&theme=${topic}&first=${recommended.id}`, fen: recommended.line[0].before, icon: "arrow" },
    { label: labels.review[language], title: ko ? "놓친 전술" : "Missed tactics", detail: count(review.length), href: review.length ? "mode=review" : "mode=history", fen: firstMiss?.line[0].before, icon: "retry" },
  ] as const;
  return <div className={styles.home}>
    <section className={styles.modes}>
      <Link href="/lab/puzzles?mode=daily" className={styles.daily}>
        <span className={styles.dailyBoard}><Diagram fen={today.line[0].before} black={today.line[0].color === "b"} last={today.lead.at(-1)} /></span>
        <div>
          <div className={styles.date}><LabIcon name="calendar" /><strong>{labels.daily[language]}</strong><span>{now.getMonth() + 1}. {now.getDate()}</span>
            {todayDone && <LabIcon name="complete" />}<span className={common.action}><LabIcon name="start" /></span>
          </div>
          <h1>{today.title[language]}</h1>
          <p>{today.id === legalMate.id ? (ko ? "흑이 퀸을 잡았습니다. 백의 두 수로 체크메이트!" : "Black took the queen. White mates in two!") : today.goal[language]}</p>
          <div className={styles.category}>{today.phase[language]}　/　{today.topic[language]}<span>·</span><b>{today.rating?.toLocaleString("en-US")}</b></div>
        </div>
      </Link>
      <Link href="/lab/puzzles?mode=free" className={styles.mode}>
        <span><LabIcon name="free" /><LabIcon name="arrow" /></span>
        <div><h2>{labels.free[language]}</h2><p>{ko ? "시간 제한 없이 연습" : "Practice without a clock"}</p></div>
      </Link>
      <Link href="/lab/puzzles?mode=timed" className={styles.mode}>
        <span><LabIcon name="timed" /><LabIcon name="arrow" /></span>
        <div><h2>{labels.timed[language]}</h2><p>{timedActive ? (ko ? "이어서 풀기" : "Resume run") : ko ? `3분　/　최고 ${progress.best}문제` : `3 min　/　Best: ${progress.best}`}</p></div>
      </Link>
    </section>
    <Themes />
    <section>
      <header className={`${styles.heading} ${styles.training}`}>
        <h2>{ko ? "나의 훈련" : "My practice"}</h2>
        <div>
          <Link className={styles.fen} href="/lab/puzzles?mode=custom" title={labels.custom[language]}>+ FEN</Link>
          <span>{ko ? "이번 주" : "This week"}</span>{week}
          <Link className={common.iconLink} href="/lab/puzzles?mode=history" title={labels.history[language]} aria-label={labels.history[language]}><LabIcon name="history" /></Link>
        </div>
      </header>
      <div className={styles.columns}>
        {training.map(({ label, title, detail, href, fen, icon }, i) => <Link key={title} href={`/lab/puzzles?${href}`} className={styles.trainingCard}>
          <div className={styles.thumb}>{fen ? <Diagram fen={fen} black={fen.split(" ")[1] === "b"} /> : <LabIcon name={i ? "history" : "openings"} />}</div>
          <div><span>{label}</span><h3>{title}</h3><p>{detail}</p></div><LabIcon name={icon} />
        </Link>)}
      </div>
    </section>
  </div>;
}
