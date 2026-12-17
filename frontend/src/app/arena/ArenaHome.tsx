"use client";

import { useEffect, useRef } from "react";
import Image from "next/image";
import { ArenaLink as Link, useArenaHref } from "./ArenaShell";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelName } from "@/features/arena/data/format";
import { useArenaMatches } from "@/features/arena/data/queries";
import type { MatchSummary } from "@/features/arena/data/types";
import ArenaElo from "./ArenaElo";
import styles from "./arena-site.module.css";

// Coordinates from the 460.8 × 289.28 Figma constellation. The SVGs retain
// their original art and aspect ratios; only the whole assembly scales.
const constellation = [
  ["knight-guides", 5.56, 1.77, 409.6, 279.341, 0],
  ["knight-orbit", 27.38, 8.65, 208.512, 208.512, .31],
  ["knight-neck", 37.34, 22.75, 65.4848, 46.2848, .35],
  ["knight-front", 41.23, 33.81, 77.0306, 60.3905, .5],
  ["knight-mane", 42.34, 12.57, 85.952, 108.992, .42],
  ["knight-inner", 47.94, 14.89, 51.008, 115.008, .62],
  ["knight-base", 39.01, 54.16, 102.618, 36.0577, .8],
  ["knight-lines", 38.23, 19.75, 93.0818, 100.762, .68],
  ["knight-base-lines", 39.88, 55.56, 93.248, 26.688, .9],
  ["star-01", 43.97, 22.26, 4.352, 4.352, .14],
  ["star-02", 47.74, 18.96, 2.944, 2.944, .23],
  ["star-03", 51.06, 17.17, 3.072, 3.072, .29],
  ["star-04", 55.47, 18.45, 3.328, 3.328, .35],
  ["star-05", 57.43, 27.32, 3.226, 3.226, .41],
  ["star-06", 50.72, 29.03, 3.584, 3.584, .46],
  ["star-07", 48.24, 33.49, 3.379, 3.379, .52],
  ["star-08", 37.15, 31.75, 3.2, 3.2, .57],
  ["star-09", 39.69, 38.01, 2.816, 2.816, .62],
  ["star-10", 49.92, 40.58, 3.328, 3.328, .68],
  ["star-11", 53.54, 45.02, 3.2, 3.2, .73],
  ["star-12", 43.46, 53.74, 3.968, 3.968, .78],
  ["star-13", 56.51, 53.74, 3.968, 3.968, .83],
  ["star-14", 38.76, 65.73, 3.738, 3.738, .88],
  ["star-15", 60.71, 65.73, 3.738, 3.738, .93],
  ["eye-halo", 40.56, 16.81, 35.84, 35.84, 1.14],
  ["eye-rays", 41.94, 19.03, 23.04, 23.04, 1.14],
  ["eye-core", 43.93, 22.19, 4.736, 4.736, 1.14],
] as const;

function Constellation() {
  return <div className={styles.constellation}>
    {constellation.map(([file, left, top, width, height, delay]) => <Image key={file} alt="" unoptimized loading="eager" src={`/arena/${file}.svg`}
      width={Math.round(width)} height={Math.round(height)} className={`${styles.constellationPart} ${file.startsWith("star") ? styles.star : file.startsWith("eye") ? styles.eye : ""}`}
      style={{ left: `${left}%`, top: `${top}%`, width: `${width / 460.8 * 100}%`, height: "auto", animationDelay: `${delay}s` }} />)}
    <h1 className={styles.wordmark}>Foresight <span>Arena</span></h1>
  </div>;
}

function MatchRow({ match }: { match: MatchSummary }) {
  const href = useArenaHref();
  const live = match.status === "running";
  const status = live ? "LIVE" : match.status === "queued" ? "대기 중" : match.result && match.result !== "*" ? match.result : "종료";
  return <Link href={href(`/live?match=${encodeURIComponent(match.id)}`)} className={styles.heroMatch} data-live={live}>
    <span className={styles.matchStatus}>{live && <i className={styles.liveDot} />}{status}<small>{!live && new Date(match.created_at).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul" })}</small></span>
    <span className={styles.matchPair}><span><ModelIcon model={match.white} size={16} />{modelName(match.white)}</span><small>VS</small><span><ModelIcon model={match.black} size={16} />{modelName(match.black)}</span></span>
  </Link>;
}

export default function ArenaHome() {
  const href = useArenaHref();
  const homeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const home = homeRef.current;
    if (!home || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(entries => {
      for (const { target, isIntersecting } of entries) {
        (target as HTMLElement).dataset.scrollVisible = String(isIntersecting);
      }
    }, { threshold: 0.04 });
    const targets = home.querySelectorAll<HTMLElement>("[data-scroll-reveal]");
    for (const target of targets) {
      const rect = target.getBoundingClientRect();
      target.dataset.scrollVisible = String(rect.bottom > 0 && rect.top < window.innerHeight);
      observer.observe(target);
    }
    return () => observer.disconnect();
  }, []);
  const active = useArenaMatches({ limit: 4, active: true });
  const recent = useArenaMatches({ limit: 4 });
  const running = active.data?.matches ?? [];
  const matches = [...running, ...(recent.data?.matches ?? []).filter(match => !running.some(item => item.id === match.id))].slice(0, 4);
  const failed = active.isError && recent.isError;
  const loading = active.isPending || recent.isPending;

  return <div ref={homeRef} className={styles.home}>
    <section className={styles.hero} aria-label="Foresight Arena 홈">
      <div className={styles.heroBackground} aria-hidden="true" />
      <div className={styles.spotlight} aria-hidden="true" />
      <div className={styles.heroContent} data-scroll-reveal>
        <p className={styles.slogan}>AI CHESS BENCHMARKING · LIVE ENGINE TELEMETRY</p>
        <Constellation />
        <div className={styles.heroMatches} aria-label="실시간 및 최근 대국">
          {matches.map(match => <MatchRow key={match.id} match={match} />)}
          {matches.length === 0 && <div className={styles.heroEmpty} role="status">
            <strong>{failed ? "대국 목록을 불러오지 못했습니다" : loading ? "대국을 불러오는 중입니다" : "등록된 대국이 없습니다"}</strong>
            <p>{failed ? "서버 연결을 확인하고 다시 시도해 주세요." : "실시간 경기와 이전 대국을 Live에서 관전할 수 있습니다."}</p>
            {failed && <button type="button" onClick={() => { void active.refetch(); void recent.refetch(); }}>다시 시도</button>}
          </div>}
          <div className={styles.heroActions}><Link href={href("/live")}>Live 관전 →</Link><Link href={href("/schedule")}>전체 일정 →</Link></div>
        </div>
      </div>
      <a className={styles.scrollHint} href="#arena-elo">SCROLL TO EXPLORE <span>⌄</span></a>
    </section>
    <section className={styles.eloSection} id="arena-elo" aria-labelledby="arena-elo-title">
      <div className={styles.eloInner} data-scroll-reveal>
        <div className={styles.sectionHeading}><div><small>FORESIGHT ARENA · BENCHMARKING</small><h2 id="arena-elo-title">Elo 레이팅</h2></div><Link href={href("/leaderboard")}>리더보드 →</Link></div>
        <ArenaElo />
      </div>
    </section>
    <section className={styles.contact} aria-label="모델 등록 문의">
      <div className={styles.contactBackground} aria-hidden="true" />
      <div className={styles.contactContent} data-scroll-reveal><small>문의</small><h2>당신의 엔진을 시험하세요!</h2><p>모델 등록 &nbsp; / &nbsp; API &nbsp; / &nbsp; 일반</p><a href="mailto:official@fsight.app"><Image src="/arena/contact-mail.svg" alt="" width={18} height={18} unoptimized />official@fsight.app</a></div>
    </section>
  </div>;
}
