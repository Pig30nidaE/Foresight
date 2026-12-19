import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import type { AnalyzedMove, BothPlayersAnalysis, ReviewLine } from "@/shared/types";
import { bestLine, grades, matches, notation, score, type Filter, type Side } from "./position";
import { Icon, PlayerColumns, TierLabel } from "./ReviewElements";
import Signature from "./Signature";
import styles from "./review.module.css";

export interface Replay {
  line: ReviewLine;
  positions: { fen: string; san: string }[];
  ply: number;
}

function VariationCard({ replay, onPly, onReturn }: {
  replay: Replay;
  onPly: (ply: number) => void;
  onReturn: () => void;
}) {
  const { t } = useTranslation();
  const active = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    const cell = active.current;
    if (!cell?.parentElement) return;
    const strip = cell.parentElement;
    strip.scrollLeft = cell.offsetLeft - (strip.clientWidth - cell.offsetWidth) / 2;
  }, [replay.ply]);
  return (
    <div className={`${styles.moveCard} ${styles.variation}`}>
      <div>
        <b><Icon name="variation" />{t("review.suggestedLine")} · {replay.line.rank}</b>
        <span>{score(replay.line)} · d{replay.line.depth}</span>
      </div>
      <div className={styles.strip}>
        {replay.positions.map(({ san }, ply) => (
          <button type="button" key={ply} ref={ply === replay.ply ? active : undefined} onClick={() => onPly(ply)}
            aria-pressed={ply === replay.ply}>{san || "0"}</button>
        ))}
      </div>
      <div>
        <span>{replay.ply} / {replay.line.pv.length}</span>
        <button type="button" className={styles.outline} onClick={onReturn}>{t("review.backToGame")}</button>
      </div>
    </div>
  );
}

function MoveCard({ move, moves, index, onLine, onShare, onNext }: {
  move: AnalyzedMove;
  moves: AnalyzedMove[];
  index: number;
  onLine: (line: ReviewLine) => void;
  onShare: () => void;
  onNext: () => void;
}) {
  const { t, language } = useTranslation();
  const [dismissed, setDismissed] = useState(false);
  const best = bestLine(move);
  const brilliant = move.tier === "brilliant";
  if (brilliant && !dismissed) return <Signature onShare={onShare} onDismiss={() => setDismissed(true)} />;
  return (
    <div className={styles.moveCard}>
      <div className={styles.moveGrade}>
        <b>{notation(move)}</b>
        <TierLabel tier={move.tier} />
        <span>{score(move.played, move.color, 1)}</span>
      </div>
      <p>{move.tier ? t(`review.desc.${move.tier}`) : t("review.uncertainDesc")}</p>
      <div className={styles.best}>
        {brilliant ? (
          <>
            {index < moves.length - 1 && (
              <button type="button" onClick={onNext} aria-label={t("ga.aria.nextMove")}>
                <Icon name="continuation" /><strong>{moves.slice(index + 1, index + 4).map((next) => next.san).join("  ")}</strong>
              </button>
            )}
            <button type="button" className={styles.outline} onClick={onShare}><Icon name="share" />{language === "en" ? "Share" : "공유"}</button>
          </>
        ) : (
          <>
            <span>{t("review.best")} <strong>{best?.san ?? "—"}</strong></span>
            {best && <button type="button" className={styles.outline} onClick={() => onLine(best)}>
              <Icon name="variation" />{language === "en" ? "View best line" : "최선 수순 보기"}
            </button>}
          </>
        )}
      </div>
    </div>
  );
}

interface MovesProps {
  data: BothPlayersAnalysis;
  moves: AnalyzedMove[];
  index: number;
  filter: Filter;
  replay: Replay | null;
  onSelect: (index: number, filter?: Filter) => void;
  onFilter: (filter: Filter) => void;
  onLine: (line: ReviewLine | null) => void;
  onPly: (ply: number) => void;
  onShare: () => void;
}

type Row = { number: number } & Partial<Record<Side, number>>;
const sides = ["white", "black"] as const;

export default function ReviewMoves({ data, moves, index, replay, filter, onSelect, onFilter, onLine, onPly, onShare }: MovesProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const [descending, setDescending] = useState(true);
  const list = useRef<HTMLDivElement>(null);
  const selected = useRef<HTMLButtonElement>(null);
  const rows = useMemo(() => {
    const result: Row[] = [];
    moves.forEach((move, i) => {
      if (!matches(move, filter)) return;
      let row = result.at(-1);
      if (row?.number !== move.move_number) {
        row = { number: move.move_number };
        result.push(row);
      }
      row[move.color] = i;
    });
    return descending ? result.reverse() : result;
  }, [moves, filter, descending]);

  useLayoutEffect(() => {
    const viewport = list.current;
    const cell = selected.current;
    if (!cell || !viewport) return;
    if (viewport.contains(document.activeElement)) cell.focus({ preventScroll: true });
    const { top, bottom } = viewport.getBoundingClientRect();
    const bounds = cell.getBoundingClientRect();
    if (bounds.top < top) viewport.scrollTop += bounds.top - top - 3;
    else if (bounds.bottom > bottom) viewport.scrollTop += bounds.bottom - bottom + 3;
  }, [index, rows]);

  const move = moves[index];
  // Only the full game has arrow navigation. In a variation arrows step the
  // suggested line, and with a filter they leave the filtered results.
  const roving = !replay && filter === "all";
  return (
    <>
      {replay ? <VariationCard replay={replay} onPly={onPly} onReturn={() => onLine(null)} /> : move && (
        <MoveCard key={move.halfmove} move={move} moves={moves} index={index} onLine={onLine} onShare={onShare} onNext={() => onSelect(index + 1)} />
      )}
      <div className={styles.listHeading}>
        <h3>{t("ga.movesList")}</h3>
        <select aria-label={t("review.filter")} value={filter} onChange={(event) => onFilter(event.target.value as Filter)}>
          <option value="all">{t("ga.all")}</option>
          {grades.map((grade) => <option key={grade} value={grade}>{grade === "unclassified" ? t("review.unclassified") : t(`review.tier.${grade}`)}</option>)}
        </select>
        <button type="button" aria-pressed={descending} onClick={() => setDescending(!descending)}>
          {descending ? (en ? "Latest first" : "최신 수부터") : (en ? "Oldest first" : "첫 수부터")}<Icon name="sort" />
        </button>
      </div>
      <PlayerColumns data={data} numbered />
      <div className={styles.moveList} ref={list}>
        {rows.map((row) => (
          <div key={row.number} className={styles.row}>
            <span>{row.number}</span>
            {sides.map((side) => {
              const i = row[side];
              if (i === undefined) return <span key={side} />;
              const item = moves[i];
              const best = bestLine(item);
              const loss = item.quality_loss === null ? "—" : `${(item.quality_loss * 100).toFixed(1)}%`;
              const hint = `${notation(item)}${item.annotation ?? ""} · ${t("review.qualityLoss")} ${loss}`;
              return (
                <button type="button" key={side} aria-pressed={i === index} data-grade={item.tier} title={hint}
                  tabIndex={roving && i !== index ? -1 : 0}
                  ref={i === index ? selected : undefined} onClick={() => onSelect(i, filter)}>
                  <span className="sr-only">{hint}</span>
                  <span aria-hidden>{item.san}</span><TierLabel tier={item.tier} />
                  {best && best.uci !== item.uci && <small>→ {best.san}</small>}
                </button>
              );
            })}
          </div>
        ))}
        {!rows.length && <p>{t("ga.noMoves")}</p>}
      </div>
    </>
  );
}
