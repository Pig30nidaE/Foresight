import type { AnalyzedMove, BothPlayersAnalysis, ReviewLine } from "@/shared/types";
import { useTranslation } from "@/shared/lib/i18n";
import { bestLine, notation, score } from "./position";
import { Icon, ReviewDialog, TierLabel } from "./ReviewElements";
import styles from "./review.module.css";

export default function EngineDetails({ data, move, line, onLine, onClose }: {
  data: BothPlayersAnalysis;
  move?: AnalyzedMove;
  line?: ReviewLine;
  onLine: (line: ReviewLine) => void;
  onClose: () => void;
}) {
  const { t, language } = useTranslation();
  const best = move && bestLine(move);
  const heading = data.phase === "preview" ? t("review.previewResult") : t("review.finalResult");
  const formatLoss = (value: number | null, unit: string) => value === null ? "—" : `${(value * 100).toFixed(1)}${unit}`;
  return (
    <ReviewDialog label={heading} className={styles.engine} onClose={onClose}>
      <header><h2>{heading}</h2><button type="button" onClick={onClose} aria-label={t("ga.close")}><Icon name="close" /></button></header>
      <p>{data.engine} · {t("review.targetDepth").replace("{depth}", String(data.depth))}</p>
      <p>{t("review.nodeBudget").replace("{nodes}", data.nodes_budget.toLocaleString())}</p>
      {move && (
        <>
          <h3>{notation(move)}{move.annotation}<TierLabel tier={move.tier} /></h3>
          <p>{move.tier ? t(`review.desc.${move.tier}`) : t("review.uncertainDesc")} {move.is_only_best && <strong>{t("ga.onlyBest")}</strong>}</p>
          <p>{language === "en" ? "Scores from the mover’s perspective" : "착수한 쪽 기준 평가"} · {t(`gh.card.${move.color}`)}</p>
          <dl>
            <div><dt>{t("review.played")}</dt><dd>{score(move.played)} {move.played && <small>d{move.played.depth}</small>}</dd></div>
            <div><dt>{t("review.best")}</dt><dd>{score(best)} {best && <small>d{best.depth}</small>}</dd></div>
            <div><dt>{t("review.qualityLoss")}</dt><dd>{formatLoss(move.quality_loss, "%")}</dd></div>
            <div><dt>{t("review.pointsLoss")}</dt><dd>{formatLoss(move.expected_score_loss, " pp")}</dd></div>
          </dl>
          {move.refined && <p>{t("review.refined")}</p>}
          {move.played && !move.uncertainty && <p>{t("review.wdl")} {([move.played.wdl.wins, move.played.wdl.draws, move.played.wdl.losses]).map((v) => `${(v / 10).toFixed(1)}%`).join(" / ")}</p>}
          {!!move.top_moves.length && <h3>{t("review.engineLines")}</h3>}
          {move.top_moves.map((candidate) => (
            <button type="button" key={candidate.uci} className={styles.candidate} aria-pressed={line?.uci === candidate.uci}
              onClick={() => onLine(candidate)}>
              <b>{candidate.rank}. {candidate.san}</b><strong>{score(candidate)} · d{candidate.depth}</strong>
              <span>{candidate.pv_san}</span>
            </button>
          ))}
        </>
      )}
      <p className={styles.note}>{t("review.metricNote")}</p>
    </ReviewDialog>
  );
}
