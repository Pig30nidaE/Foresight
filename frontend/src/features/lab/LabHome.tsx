"use client";

import Image from "next/image";
import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { Diagram } from "./Diagram";
import { LabIcon } from "./LabIcon";
import { LabNavigation, sections } from "./LabNavigation";
import LabPreview from "./LabPreview";
import { notation, text, trap } from "./practice";
import styles from "./home.module.css";

const copy = {
  puzzles: [
    text("퀸을 내주고도 이길 수 있을까요?", "Can you win without your queen?"),
    text("오늘의 퍼즐부터 내 경기에서 놓친 수까지.", "Solve the daily puzzle or revisit a move you missed."),
    text("자유 퍼즐 / 데일리 / 3분 타임어택", "Free play / Daily / 3-minute sprint"),
  ],
  analysis: [
    text("5...Bxd1 대신 다른 수를 뒀다면?", "What if Black hadn’t played 5...Bxd1?"),
    text("기보를 한 수씩 넘기며 엔진 수순과 비교하세요.", "Step through your moves and compare the engine lines."),
    text("Stockfish 18 / PGN · FEN", "Stockfish 18 / PGN · FEN"),
  ],
  openings: [
    text("같은 첫 수에서 어디까지 달라질까요?", "How many ways can the same opening unfold?"),
    text("오프닝을 고르면 해당 국면이 분석에서 열립니다.", "Pick a line to open its final position in analysis."),
    text("1. e4 / 1. d4", "1. e4 / 1. d4"),
  ],
  lessons: [
    text("퀸보다 체크가 중요한 순간", "When check is worth more than a queen"),
    text("핀을 읽고 강제 수를 찾은 뒤 직접 풀어보세요.", "Read the pin, find the forcing moves, then try it yourself."),
    text("전술 기초 / 6개 레슨", "Tactics fundamentals / 6 lessons"),
  ],
};

const openings = [
  {
    name: "King’s Pawn Game", pgn: "1. e4", number: 1,
    lines: [["e5", "Open Game"], ["c5", "Sicilian Defense"], ["e6", "French Defense"], ["c6", "Caro-Kann Defense"]],
  },
  {
    name: "Italian Game", pgn: "1. e4 e5 2. Nf3 Nc6 3. Bc4", number: 3,
    lines: [["Bc5", "Giuoco Piano"], ["Nf6", "Two Knights Defense"], ["Be7", "Hungarian Defense"], ["d6", "Paris Defense"]],
  },
];

function OpeningCards() {
  return <div className={styles.openings}>
    {openings.map(({ name, pgn, number, lines }) => (
      <article key={name}>
        <Link href="/lab/openings" className={styles.openingTitle}>
          <span><Diagram fen={notation(pgn).at(-1)!.after} /></span>
          <span><b>{name}</b><small>{pgn}</small></span>
        </Link>
        {lines.map(([move, title]) => <Link key={move} className={styles.openingLine} href={`/lab/analysis?pgn=${encodeURIComponent(`${pgn} ${move}`)}`}>
          <b>{number}... {move}</b>{title}
        </Link>)}
      </article>
    ))}
  </div>;
}

export default function LabHome() {
  const { language } = useSettings();
  return <div className={styles.home}>
    <header className={styles.hero}>
      <span className={styles.heroBoard}><Diagram fen={trap[8].after} last={trap[8]} marker /></span>
      <h1><span><Image alt="" src="/chess/knight.png" width={16} height={21} unoptimized /></span>Foresight Lab</h1>
      <p>Think beyond the next move</p>
    </header>
    <LabNavigation shortcuts />
    {sections.map(({ slug, ...labels }) => {
      const [title, description, meta] = copy[slug];
      return <section key={slug} className={styles.section}>
        <Link className={styles.intro} href={`/lab/${slug}`}>
          <h2>{labels[language]}<span><LabIcon name="open" /></span></h2>
          <strong>{title[language]}</strong>
          <p>{description[language]}</p>
          <small>{meta[language]}</small>
        </Link>
        {slug === "openings" ? <OpeningCards /> : <LabPreview type={slug} label={labels[language]} />}
      </section>;
    })}
  </div>;
}
