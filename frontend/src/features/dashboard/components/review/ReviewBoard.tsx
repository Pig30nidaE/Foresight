import { useMemo } from "react";
import Link from "next/link";
import { DEFAULT_POSITION } from "chess.js";
import { ChevronsLeft, ChevronsRight, Info, StepForward } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import type { AnalyzedMove, BothPlayersAnalysis, PlayerAnalysis, ReviewLine } from "@/shared/types";
import ChessBoard from "../ChessBoard";
import { bestLine, notation, score, squares, whiteShare, type MatchInfo, type Side } from "./position";
import { Icon, TierLabel } from "./ReviewElements";
import type { Replay } from "./ReviewMoves";
import styles from "./review.module.css";

function PlayerBar({ player, info, lastPly, bottom }: {
  player: PlayerAnalysis;
  info: MatchInfo;
  lastPly: number;
  bottom?: boolean;
}) {
  const { t } = useTranslation();
  const { elo, delta } = info[player.color];
  const time = lastPly < 0 ? info.initial : info.clocks[lastPly];
  return (
    <div className={styles.player} data-side={player.color} data-bottom={bottom}>
      <span className="sr-only">{t(`gh.card.${player.color}`)}</span>
      <b title={player.username}>{player.username}</b>
      {elo && <span>{elo}</span>}
      {delta !== null && <span data-gain={delta > 0}>{delta > 0 && "+"}{delta}</span>}
      <strong>{time ?? "—"}</strong>
    </div>
  );
}

function EvaluationBar({ line, mover, orientation }: { line: ReviewLine | null; mover: Side; orientation: Side }) {
  const { t } = useTranslation();
  const white = whiteShare(line, mover);
  const top = orientation === "white" ? "black" : "white";
  const boundary = white === null ? 50 : Math.min(96, Math.max(4, (top === "white" ? white : 1 - white) * 100));
  const value = score(line, mover, 1);
  const description = `${t("review.graph")}: ${white === null ? "—" : `${(white * 100).toFixed(1)}%`} · ${value}`;
  return (
    <div className={styles.evaluation} role="img" aria-label={description} title={description}>
      <span>{t(`gh.card.${top}`)}</span>
      <div className={styles.bar} data-top={top}>
        {line && <i style={{ height: `${boundary}%` }} />}
        <b style={{ top: `${boundary}%` }}>{value}</b>
      </div>
      <span>{t(`gh.card.${orientation}`)}</span>
    </div>
  );
}

interface BoardProps {
  data: BothPlayersAnalysis;
  info: MatchInfo;
  orientation: Side;
  moves: AnalyzedMove[];
  index: number;
  replay: Replay | null;
  nextKey: number;
  onGo: (index: number) => void;
  onDetails: () => void;
  onShare: () => void;
}

export default function ReviewBoard({ data, info, orientation, moves, index, replay, nextKey, onGo, onDetails, onShare }: BoardProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const [top, bottom] = orientation === "white" ? [data.black_analysis, data.white_analysis] : [data.white_analysis, data.black_analysis];
  const move = moves[index];
  const reply = moves[index + 1];
  const ply = replay?.ply ?? index;
  const end = replay ? replay.line.pv.length : moves.length - 1;
  const current = replay?.positions[ply];
  const previous = replay ? replay.line.pv[ply - 1] : move?.uci;
  const next = replay?.line.pv[ply];
  const lastMove = useMemo(() => previous ? squares(previous) : undefined, [previous]);
  const arrows = useMemo(() => next ? [{ startSquare: next.slice(0, 2), endSquare: next.slice(2, 4), color: "rgba(24,113,90,.82)" }] : undefined, [next]);
  const puzzle = useMemo(() => {
    if (!move) return null;
    // The puzzle starts from the displayed position. At resignation the played line can still contain a reply.
    const pv = reply && reply.fen_before === move.fen_after && !reply.uncertainty ? bestLine(reply)?.pv : undefined;
    const solution = pv ?? (!move.uncertainty && move.played?.pv[0] === move.uci ? move.played.pv.slice(1) : null);
    if (!solution?.length) return null;
    return new URLSearchParams({
      fen: move.fen_after, before: move.fen_before, last: move.uci,
      solution: (solution.length > 128 ? solution.slice(0, 128) : solution).join(" "),
    });
  }, [move, reply]);
  const clockPly = (side: Side) => move ? move.halfmove - (side !== move.color ? 1 : replay ? 2 : 0) : -1;
  const previousLabel = replay ? t("review.prevLine") : t("ga.aria.prevMove");
  const nextLabel = replay ? t("review.nextLine") : t("ga.aria.nextMove");
  const details = en ? "Engine details and lines" : "엔진 상세 평가와 추천 수순";
  const share = en ? "Share position" : "국면 공유";
  const solve = en ? "Solve as puzzle" : "퍼즐로 풀기";
  return (
    <section className={styles.boardPane} aria-label={t("ga.board")}>
      <div className={styles.toolbar}>
        <div className={styles.controls}>
          <button type="button" title={previousLabel} aria-label={previousLabel} disabled={ply <= 0} onClick={() => onGo(ply - 1)}><Icon name="prev" /></button>
          <button type="button" title={nextLabel} aria-label={nextLabel} disabled={ply >= end} onClick={() => onGo(ply + 1)}><Icon name="next" /></button>
        </div>
        <div className={styles.current} aria-live="polite" aria-atomic="true">
          {replay ? <><strong>{current?.san || t("review.suggestedLine")}</strong><span>{ply}/{end}</span></> : move && (
            <><strong>{notation(move)}</strong> <TierLabel tier={move.tier} /></>
          )}
        </div>
        <div className={styles.shortcuts}>
          <button type="button" title={t("review.first")} aria-label={t("review.first")} disabled={ply <= 0} onClick={() => onGo(0)}><ChevronsLeft size={16} /></button>
          <button type="button" title={t("review.last")} aria-label={t("review.last")} disabled={ply >= end} onClick={() => onGo(end)}><ChevronsRight size={16} /></button>
          {!replay && <button type="button" title={t("review.nextKey")} aria-label={t("review.nextKey")} disabled={nextKey < 0} onClick={() => onGo(nextKey)}><StepForward size={15} /></button>}
        </div>
        <button type="button" title={details} aria-label={details} onClick={onDetails}><Info size={16} /></button>
        {!replay && move && <button type="button" title={share} aria-label={share} onClick={onShare}><Icon name="share" /></button>}
        {!replay && puzzle && <Link className={styles.puzzle} title={solve} aria-label={solve} prefetch={false} href={`/lab/puzzles?${puzzle}`}>
          <Icon name="puzzle" /><span>{solve}</span>
        </Link>}
      </div>
      <PlayerBar player={top} info={info} lastPly={clockPly(top.color)} />
      <div className={styles.position}>
        <EvaluationBar line={replay ? (ply <= 1 ? replay.line : null) : move?.uncertainty ? null : move?.played ?? null}
          mover={move?.color ?? "white"} orientation={orientation} />
        <ChessBoard fen={current?.fen ?? move?.fen_after ?? DEFAULT_POSITION} orientation={orientation} lastMove={lastMove} arrows={arrows} />
      </div>
      <PlayerBar player={bottom} info={info} lastPly={clockPly(bottom.color)} bottom />
    </section>
  );
}
