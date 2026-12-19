import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import Link from "next/link";
import { ChartNoAxesCombined, History, Target } from "lucide-react";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform } from "@/shared/types";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { analysisReportOptions } from "./analysisReport";
import { ErrorMessage, Loading, Pager, ProfileDialog, shortDate } from "./controls";
import type { AnalysisReport, MeProfile } from "./types";
import { drillId } from "./drillId";
import styles from "./games.module.css";
import ui from "./profile.module.css";

const bucketLabels = {
  ko: { "30+": "30초 이상", "10-29": "10~29초", "<10": "10초 미만" },
  en: { "30+": "30s or more", "10-29": "10–29s", "<10": "Under 10s" },
};
const platforms = { "chess.com": "Chess.com", lichess: "Lichess" };
const drillSize = 3;

function countLabel(count: number, noun: string) {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

function ReportSummary({ report }: { report: AnalysisReport }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const { games, wins, losses, draws, rating, rating_change: change, openings, clock_buckets: buckets } = report;
  const scale = Math.max(.15, ...buckets.map(({ mistakes, moves }) => moves ? mistakes / moves : 0));
  return (
    <>
      <section>
        <div className="flex min-h-[58px] items-center gap-3">
          <b className="text-[46px] leading-tight">{rating?.toLocaleString(language) ?? "—"}</b>
          {change !== null && <span className={change < 0 ? "text-lg text-chess-accent" : "text-lg text-chess-analysis"}>{change > 0 ? "+" : ""}{change}</span>}
        </div>
        <p className="mt-1 font-medium text-chess-muted">{ko ? `${games}판　 ${wins}승　${draws}무　${losses}패` : `${countLabel(games, "game")}　 ${wins} W　${draws} D　${losses} L`}</p>
      </section>
      <section>
        <header className={styles.subhead}><h3>{ko ? "남은 시간별 실수율" : "Errors by clock time"}</h3><span>{ko ? "실수 / 전체 착수" : "Errors / moves"}</span></header>
        {buckets.some((b) => b.moves) ? buckets.map(({ bucket, mistakes, moves }) => {
          const rate = moves ? 100 * mistakes / moves : null;
          return (
            <div key={bucket} className={styles.clock} data-low={bucket === "<10"}>
              <span>{bucketLabels[language][bucket]}</span>
              <span className={styles.meter}><span style={{ width: `${(rate ?? 0) / scale}%` }} /></span>
              <span>{mistakes} / {moves}</span><b>{rate === null ? "—" : `${Math.round(rate)}%`}</b>
            </div>
          );
        }) : <p className="py-5 text-sm text-chess-muted">{ko ? "남은 시간이 기록된 대국이 없습니다." : "No games with clock data."}</p>}
      </section>
      <section>
        <header className={styles.subhead}><h3>{ko ? "주요 오프닝" : "Top openings"}</h3><span>{ko ? "대국 수　　　　 승률" : "Games　　 Win rate"}</span></header>
        {openings.slice(0, 3).map(({ name, games, wins }) => (
          <Link key={name} className={styles.opening} href={`/lab/openings?${new URLSearchParams({ q: name })}`}>
            <span>{name}</span><span>{games}</span><span>{Math.round(100 * wins / games)}%</span>
          </Link>
        ))}
        {!openings.length && <p className="py-5 text-sm text-chess-muted">{ko ? "기록된 오프닝이 없습니다." : "No openings recorded."}</p>}
      </section>
    </>
  );
}

function Insight({ report }: { report: AnalysisReport }) {
  const ko = useTranslation().language === "ko";
  const low = report.clock_buckets.find((row) => row.bucket === "<10");
  const high = report.clock_buckets.find((row) => row.bucket === "30+");
  const ratio = low?.moves && high?.moves && high.mistakes ? (low.mistakes / low.moves) / (high.mistakes / high.moves) : null;
  return (
    <section className={styles.insight}>
      {ratio === null ? (
        <>
          <div><h2>{ko ? "놓친 체크" : "Missed checks"}</h2><p>{ko ? `최근 실수 ${report.mistakes}회 중` : `Out of ${countLabel(report.mistakes, "recent mistake")}`}</p></div>
          <b>{report.missed_checks}</b>
        </>
      ) : (
        <>
          <div><h2>{ko ? "10초 미만일 때 실수율" : "Error rate under 10 seconds"}</h2><p>{ko ? "30초 이상 남았을 때와 비교" : "Compared with 30 seconds or more"}</p></div>
          <b>{Number(ratio.toFixed(1))}<small>{ko ? "배" : "×"}</small></b>
        </>
      )}
    </section>
  );
}

function DrillList({ report, platform }: { report: AnalysisReport; platform?: Platform }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [requestedPage, setPage] = useState(1);
  const [selection, setSelection] = useState<string | null>(null);
  const { drills, missed_checks: missed, mistakes } = report;
  const selected = selection ? drills.find(drill => drillId(drill) === selection) : undefined;
  const page = Math.min(requestedPage, Math.max(1, Math.ceil(drills.length / drillSize)));
  const start = (page - 1) * drillSize;
  const label = ko ? "복기" : "Review";
  return (
    <>
      <section>
        <header className={styles.subhead}>
          <h3>{ko ? "복기할 국면" : "Positions to review"}</h3>
          <span>{ko ? `실수 ${mistakes}회 중 놓친 체크 ${missed}회` : `${countLabel(missed, "missed check")} / ${countLabel(mistakes, "error")}`}</span>
        </header>
        {drills.slice(start, start + drillSize).map((drill) => (
          <button key={drillId(drill)} className={styles.drill} onClick={() => setSelection(drillId(drill))} aria-haspopup="dialog">
            <time dateTime={drill.played_at}>{shortDate(drill.played_at)}</time><span>{drill.opponent}</span>
            <b>{drill.move_number}{drill.color === "white" ? "." : "..."}{drill.san}?</b>
            <span>{drill.missed_check ? (ko ? "놓친 체크" : "Missed check") : drill.tier[0].toUpperCase() + drill.tier.slice(1)}</span>
            <ChartNoAxesCombined size={20} aria-label={label} />
          </button>
        ))}
        {!drills.length && <p className="py-6 text-sm text-chess-muted">{ko ? "연습할 국면이 없습니다." : "No practice positions yet."}</p>}
        <Pager page={page} onPage={setPage} size={drillSize} total={drills.length} />
      </section>
      <section className={styles.practice}>
        {drills.length > 0 && <Link className="flex items-center justify-between gap-4" href={`/lab/puzzles?mode=mine${platform ? `&platform=${platform}` : ""}`}>
          <div>
            <h3 className="text-lg font-bold">{ko ? "상대의 위협을 먼저 확인하세요." : "Look for your opponent’s threats."}</h3>
            <p className="mt-2 text-sm text-chess-muted">{ko ? `내 경기로 연습　${drills.length}문제` : `Practice my games · ${countLabel(drills.length, "puzzle")}`}</p>
          </div>
          <span className={ui.action}><Target size={22} /></span>
        </Link>}
        <div className="flex items-center justify-between gap-3 text-sm font-medium text-chess-muted">
          <Link href="/lab/lessons/1">{ko ? "레슨　/　체크에서 벗어나기" : "Lesson　/　Escaping check"}</Link>
          <Link className={ui.icon} href="/lab/puzzles?mode=history" aria-label={ko ? "풀이 기록" : "Puzzle history"}><History size={19} /></Link>
        </div>
      </section>
      {selected && (
        <ProfileDialog title={`${label} · ${selected.opponent}`} onClose={() => setSelection(null)} width={432}>
          <PositionThumbnail fen={selected.fen} orientation={selected.color} label={ko ? "실수 직전 국면" : "Position before the error"} />
          <p className="my-3 font-bold text-chess-accent">{selected.move_number}{selected.color === "white" ? "." : "..."}{selected.san}?</p>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Link href={`/lab/analysis?review=${encodeURIComponent(selected.saved_game_id)}&ply=${selected.ply - 1}`}>{ko ? "분석판에서 열기" : "Open analysis"}</Link>
            <Link className={ui.primary} href={`/lab/puzzles?mode=mine&id=${encodeURIComponent(drillId(selected))}${platform ? `&platform=${platform}` : ""}`}><Target size={17} />{ko ? "연습" : "Practice"}</Link>
          </div>
        </ProfileDialog>
      )}
    </>
  );
}

export default function Report({ profile }: { profile: MeProfile }) {
  const ko = useTranslation().language === "ko";
  const [filter, setPlatform] = useState<Platform>();
  const { data: session } = useSession();
  const linked = profile.chesscom_username || profile.lichess_username;
  const platform = profile.chesscom_username && profile.lichess_username ? filter : undefined;
  const report = useQuery({
    ...analysisReportOptions(sessionUserKey(session), platform),
    enabled: !!linked,
  });
  if (!linked) return <div className={ui.empty}>
    <p>{ko ? "리포트를 보려면 먼저 체스 계정의 사용자명을 등록하세요." : "Register a chess username to see your report."}</p>
    <Link href="/mypage?tab=account">{ko ? "체스 계정 등록" : "Register username"}</Link>
    <Link href="/lab/lessons">{ko ? "레슨" : "Lessons"}</Link>
    <Link href="/lab/puzzles?mode=history">{ko ? "풀이 기록" : "Puzzle history"}</Link>
  </div>;
  if (report.isPending) return <Loading />;
  if (report.isError) return <ErrorMessage error={report.error} retry={report.refetch} />;
  const data = report.data;
  const selected = platform ?? (profile.chesscom_username ? "chess.com" : "lichess");
  const username = selected === "chess.com" ? profile.chesscom_username : profile.lichess_username;
  return (
    <section className={styles.report}>
      <div>
        <header className="flex min-h-10 flex-wrap items-center justify-between gap-2 font-medium">
          {profile.chesscom_username && profile.lichess_username ? (
            <select aria-label={ko ? "플랫폼" : "Platform"} value={platform ?? ""} onChange={(e) => setPlatform(e.target.value === "lichess" ? "lichess" : e.target.value === "chess.com" ? "chess.com" : undefined)}>
              <option value="">{ko ? "전체" : "All platforms"}</option><option value="chess.com">Chess.com</option><option value="lichess">Lichess</option>
            </select>
          ) : <span className="text-[17px]">{platforms[selected]}</span>}
          <span className="text-chess-muted">{data.time_control && `${data.time_control}　/　`}{ko ? `최근 ${data.days}일` : `Last ${data.days} days`}</span>
        </header>
        {!!data.games && <ReportSummary report={data} />}
      </div>
      {data.games ? (
        <div><Insight report={data} /><DrillList key={platform ?? "all"} report={data} platform={platform} /></div>
      ) : (
        <section className={ui.empty}>
          <p>{ko ? "최근 분석한 내 대국이 없습니다." : "No recently analyzed games for this account."}</p>
          {username && <Link href={`/dashboard?${new URLSearchParams({ platform: selected, username, timeClass: "blitz" })}`}>{ko ? "내 대국 분석하기" : "Analyze my games"}</Link>}
          <Link href="/lab/lessons">{ko ? "레슨" : "Lessons"}</Link>
          <Link href="/lab/puzzles?mode=history">{ko ? "풀이 기록" : "Puzzle history"}</Link>
        </section>
      )}
    </section>
  );
}
