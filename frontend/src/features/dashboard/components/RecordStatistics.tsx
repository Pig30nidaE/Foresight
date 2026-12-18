import { useMemo } from "react";
import Link from "next/link";
import { useTranslation } from "@/shared/lib/i18n";
import type { PlayerProfile, TimeClass } from "@/shared/types";
import { controlIcons, controls, dashboardHref, isTimeClass, ratingHistory, signed, winRate,
  type RecordCounts, type RecordRow, type RecordSummary, type TimeFilter } from "../records";
import RatingTrendChart from "./charts/RatingTrendChart";
import styles from "../records.module.css";

export function Score({ counts }: { counts: RecordCounts }) {
  const { t } = useTranslation();
  return <span className={styles.score}>
    <span>{counts.win}{t("gh.summary.win")}</span>
    <span>{counts.draw}{t("gh.summary.draw")}</span>
    <span>{counts.loss}{t("gh.summary.loss")}</span>
  </span>;
}

interface StatisticsProps {
  profile: PlayerProfile;
  control: TimeFilter;
  rows: RecordRow[];
  stats: RecordSummary;
  updatedAt: number;
}

export default function RecordStatistics({ profile, control, rows, stats, updatedAt }: StatisticsProps) {
  const { language, t } = useTranslation();
  const en = language === "en";
  const points = useMemo(() => ratingHistory(rows, updatedAt), [rows, updatedAt]);
  const preferred = profile.preferred_time_class;
  const featured = control !== "all" ? control : isTimeClass(preferred) && points[preferred].length
    ? preferred : rows.find((row) => points[row.control].length)?.control ?? (isTimeClass(preferred) ? preferred : "blitz");
  const last = rows.at(-1)?.date;
  const partial = rows.length >= 100 && last && updatedAt - last.getTime() < 30 * 86_400_000;

  function ratingRow(time: TimeClass) {
    const Icon = controlIcons[time];
    const series = points[time];
    const change = series.length > 1 ? series[series.length - 1].rating - series[0].rating : null;
    const rating = profile[`rating_${time}`] ?? series.at(-1)?.rating;
    return <Link key={time} scroll={false} className={styles.ratingRow} data-featured={time === featured}
      href={dashboardHref(profile.platform, profile.username, time)}>
      <Icon size={16} />
      <span>{t(`dh.tc.${time}`)}</span>
      <strong>{rating?.toLocaleString("en-US") ?? "—"}</strong>
      <span data-change={change != null && Math.sign(change)}>{signed(change)}</span>
    </Link>;
  }

  return <aside className={styles.statistics}>
    <section>
      <h2>{en ? "Rating" : "레이팅"}<small>{partial ? (en ? `Last ${rows.length} games` : `최근 ${rows.length}경기`)
        : (en ? "Last 30 days" : "최근 30일")}</small></h2>
      {ratingRow(featured)}
      <RatingTrendChart points={points[featured]} />
      {controls.map((time) => time === featured ? null : ratingRow(time))}
    </section>
    <section>
      <h2>{en ? "Top openings" : "주요 오프닝"}<small>{t("gh.summary.winRate")}</small></h2>
      {stats.openings.length === 0 && <p className={styles.emptyRow}>{t("gh.card.noOpening")}</p>}
      {stats.openings.map(({ name, games, wins }) => {
        const rate = Math.round(100 * wins / games);
        return <Link className={styles.openingRow} key={name} href={`/lab/openings?q=${encodeURIComponent(name)}`}>
          <span title={name}>{name}</span>
          <small>{games}{en ? "" : "판"}</small>
          <span className={styles.share}><span style={{ width: `${rate}%` }} data-low={rate < 50} /></span>
          <strong>{rate}%</strong>
        </Link>;
      })}
    </section>
    <section>
      <h2>{t("gh.summary.winRate")}</h2>
      {(["white", "black"] as const).map((side) => <div key={side} className={styles.sideRow}>
        <span className={styles.dot} data-side={side} />{t(`gh.card.${side}`)}
        <Score counts={stats.sides[side]} />
        <strong>{winRate(stats.sides[side])}</strong>
      </div>)}
    </section>
  </aside>;
}
