"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ChevronDown, Mail } from "lucide-react";
import PlayerSearch from "@/features/dashboard/PlayerSearch";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import styles from "./home.module.css";

const marshall = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 O-O 8. c3 d5 9. exd5 Nxd5";

export default function Home() {
  const ko = useSettings().language === "ko";
  return <>
    <section className={`${styles.hero} ${styles.checks}`} aria-labelledby="brand">
      <div className={styles.center}>
        <h1 id="brand" className={styles.brand}>
          <Image src="/chess/knight.png" alt="" width={110} height={146} loading="eager" unoptimized />
          <Image src="/chess/wordmark.png" alt="Foresight Chess" width={237} height={63} loading="eager" unoptimized />
        </h1>
        <PlayerSearch showBookmarks />
      </div>
      <a href="#records" className={styles.explore}>SCROLL TO EXPLORE<ChevronDown size={20} aria-hidden /></a>
    </section>
    <section id="records" className={styles.feature}>
      <div className={styles.columns}>
        <div className={styles.intro}>
          <p className={styles.script}>01. Match History</p>
          <h2>{ko ? <>Chess.com과 Lichess 전적을<br />한곳에서, 복기부터 습관 분석까지</> : <>Chess.com and Lichess<br />One place to review your games</>}</h2>
          <p>{ko ? "대국을 검색하고 최선수와 실수를 한 수씩 복기하세요. 개인 리포트에서 시간 압박과 오프닝에 따라 달라지는 내 습관을 확인할 수 있습니다." : "Find a game and replay each decision. See how time pressure and your opening choices shape your play in your personal report."}</p>
          <Link className={styles.primary} href="/dashboard">{ko ? "개인 전적 검색하기" : "Find games"}<ArrowRight size={18} /></Link>
        </div>
        <article className={styles.example}>
          <header><h3>{ko ? "시간 압박과 실수" : "Mistakes under pressure"}</h3><span>HABIT #01</span></header>
          <p>{ko ? "시간이 10초도 남지 않았을 때, 놓친 체크는 몇 번일까요? 30초 이상 남았을 때와 실수율을 비교해 보세요." : "How often do you miss a check with under ten seconds left? Compare your error rate with thirty seconds or more on the clock."}</p>
          <div className={styles.note}>
            <strong>Coach’s Margin Note</strong>
            {ko ? "기물을 잡기 전에 상대의 체크부터 살펴보세요. 놓쳤던 국면은 퍼즐로 다시 풀 수 있습니다." : "Look for your opponent’s checks before making a capture. Play the positions you missed as puzzles."}
          </div>
        </article>
      </div>
    </section>
    <section className={styles.feature}>
      <div className={styles.columns}>
        <div className={styles.intro}>
          <p className={styles.script}>03. Lab</p>
          <h2>{ko ? "퍼즐부터 오프닝·수순 연구, 커뮤니티 토론까지" : "Puzzles, opening study and community discussion"}</h2>
          <p>{ko ? "내 대국에서 놓친 전술을 퍼즐로 다시 풀고, 오프닝과 변형 수순을 연구해 포럼에 공유하세요." : "Practice missed tactics, explore opening variations and share your findings in the forum."}</p>
          <Link href="/lab">{ko ? "Lab 연구실 입장" : "Open Lab"}<ArrowRight size={18} /></Link>
        </div>
        <article className={`${styles.example} ${styles.line}`}>
          <header><h3>Ruy Lopez · Marshall Attack</h3><span>C89</span></header>
          <Link href={{ pathname: "/lab/analysis", query: { pgn: marshall, ply: 12 } }}>4. Ba4 Nf6 5. O-O Be7 6. Re1 b5<ArrowRight size={16} /></Link>
          <Link href={{ pathname: "/lab/analysis", query: { pgn: marshall, ply: 18 } }}>7. Bb3 O-O 8. c3 d5 9. exd5 Nxd5<ArrowRight size={16} /></Link>
          <footer><Link href="/forum">{ko ? "포럼에서 토론하기" : "Discuss in the forum"}</Link><Link href="/lab/puzzles">{ko ? "퍼즐 풀기" : "Solve puzzles"}</Link></footer>
        </article>
      </div>
    </section>
    <section className={`${styles.contact} ${styles.checks}`}>
      <small>{ko ? "문의" : "Contact"}</small>
      <h2>{ko ? "함께 이야기를 만들어볼까요?" : "Let’s talk chess."}</h2>
      <p>{ko ? "제휴 / 광고 / 일반" : "Partnerships / Advertising / General"}</p>
      <a href="mailto:official@fsight.app"><Mail size={16} aria-hidden />official@fsight.app</a>
    </section>
  </>;
}
