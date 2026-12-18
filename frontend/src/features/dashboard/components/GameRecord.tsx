"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { signIn, useSession } from "next-auth/react";
import { ChartNoAxesCombined, ExternalLink, Hourglass } from "lucide-react";
import { Chess } from "chess.js";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { useTranslation } from "@/shared/lib/i18n";
import { buildGameAnalysisHref } from "@/shared/lib/gameAnalysisHref";
import { useAnalysisQueue } from "../contexts/AnalysisQueueContext";
import { getTerminationKey, getTimeControl } from "../pgn";
import { dashboardHref, shortDate, signed, type RecordRow } from "../records";
import styles from "../records.module.css";

function preview(pgn: string | null, finalFen: string | null) {
  const clock = getTimeControl(pgn ?? "");
  const termination = getTerminationKey(pgn ?? "");
  const fields = finalFen?.split(" ");
  if (finalFen && fields?.[5]) {
    const moves = Number(fields[5]) - (fields[1] === "w" ? 1 : 0);
    return { moves, fen: finalFen, clock, termination };
  }
  if (!pgn) return null;
  const chess = new Chess();
  try {
    chess.loadPgn(pgn);
  } catch {
    return null;
  }
  const moves = chess.moveNumber() - (chess.turn() === "w" ? 1 : 0);
  return { moves, fen: chess.fen(), clock, termination };
}

interface GameRecordProps {
  row: RecordRow;
  username: string;
  accuracy: number | null;
  reviewed: boolean;
  focused: boolean;
}

export default function GameRecord({ row, username, accuracy, reviewed, focused }: GameRecordProps) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const { status } = useSession();
  const router = useRouter();
  const { stockfishDepth } = useSettings();
  const queue = useAnalysisQueue();
  const { game, side, date, change, control } = row;
  const { game_id: id, platform, white, black, pgn } = game;
  const item = queue.getItem(platform, id, stockfishDepth, pgn);
  const busy = item?.status === "queued" || item?.status === "analyzing";
  const [open, setOpen] = useState(focused);
  const details = useMemo(() => preview(pgn, game.final_fen), [pgn, game.final_fen]);
  const element = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (focused) element.current?.scrollIntoView({ block: "center" });
  }, [focused]);

  const opponent = side === "white" ? black : white;
  const ownRating = game[`rating_${side}`];
  const otherRating = side === "white" ? game.rating_black : game.rating_white;
  const difference = ownRating != null && otherRating != null ? ownRating - otherRating : null;
  const day = date?.toLocaleDateString(en ? "en-US" : "ko-KR") ?? "";
  const gameName = `${day} ${white} vs ${black}`.trim();
  const action = status !== "authenticated" ? t("gh.btn.signInToAnalyze")
    : reviewed || busy ? t("gh.btn.openAnalysisWindow") : t("review.freeStart");
  const ready = !!(item || (pgn && details?.moves));
  const reviewLabel = ready ? `${action} · ${gameName}` : t("ga.page.pgnMissing");
  const chessId = platform === "chess.com" && game.url?.match(/\/game\/live\/(\d+)/)?.[1];
  const gameUrl = chessId ? `https://www.chess.com/analysis/game/live/${chessId}/analysis` : game.url;
  const moves = details?.moves;
  const lengthKey = moves && (moves < 15 ? "utils.veryShort" : moves < 25 ? "utils.short" : moves < 40 ? "utils.mid" : moves < 60 ? "utils.long" : "utils.veryLong");

  function review() {
    const playedAt = date?.getTime();
    const href = buildGameAnalysisHref({ gameId: id, platform, username, timeClass: control, playedAt, depth: stockfishDepth, autoStart: true });
    if (status !== "authenticated") {
      void signIn(undefined, { redirectTo: href });
      return;
    }
    if (pgn && (!item || item.status === "error")) {
      queue.enqueue(platform, id, pgn, stockfishDepth, gameName, dashboardHref(platform, username, control, id, playedAt), game.review_proof);
    }
    const records = new URL(window.location.href);
    records.searchParams.set("focusGameId", id);
    if (playedAt !== undefined) records.searchParams.set("playedAt", String(playedAt));
    else records.searchParams.delete("playedAt");
    window.history.replaceState(null, "", records);
    router.push(href);
  }

  return <li ref={element} id={`game-card-${id}`} className={styles.record} data-open={open}>
    <div className={styles.row}>
      <button type="button" aria-expanded={open} className={styles.rowContent} onClick={() => setOpen(!open)}>
        <span className={styles.result} data-result={game.result}>
          <strong>{t(`gh.summary.${game.result}`)}</strong>
          <small>{date ? shortDate(date) : "—"}</small>
        </span>
        <span className={styles.preview}>
          {details && <PositionThumbnail fen={details.fen} label={gameName} />}
        </span>
        <span className={styles.opponent}>
          <strong><span className={styles.dot} role="img" data-side={side === "white" ? "black" : "white"}
            aria-label={t(side === "white" ? "gh.card.black" : "gh.card.white")} />
            <span title={opponent}>{opponent}</span></strong>
          <small>{t(`dh.tc.${control}`)}{details?.clock && `   ${details.clock}`}
            {moves != null && `   ·   ${moves}${en ? " " : ""}${t("gh.card.moves")}`}</small>
        </span>
        <span className={styles.opening} title={game.opening_name ?? undefined}>
          {game.opening_name?.replace(": ", " · ") || game.opening_eco || "—"}
        </span>
        <span className={styles.metric}>
          <strong>{accuracy != null ? `${accuracy.toFixed(1)}%` : "—"}</strong>
          <small>{en ? "Accuracy" : "정확도"}</small>
        </span>
        <span className={styles.metric}>
          <strong data-change={change != null && Math.sign(change)}>{signed(change)}</strong>
          <small>{en ? "Rating" : "레이팅"}</small>
        </span>
      </button>
      <button type="button" className={styles.review} data-reviewed={reviewed} title={reviewLabel} aria-label={reviewLabel}
        disabled={!ready || status === "loading"} onClick={review}>
        {busy ? <Hourglass size={18} /> : <ChartNoAxesCombined size={20} />}
      </button>
    </div>
    {open && <div className={styles.expanded}>
      <div>
        <strong>{username} {ownRating != null && `(${ownRating})`}</strong> · {t(`gh.card.${side}`)}
        {" vs "}<strong>{opponent} {otherRating != null && `(${otherRating})`}</strong>
        {difference != null && ` · ${signed(difference)} ${t("gh.card.diff")}`}
      </div>
      <span>{date?.toLocaleString(en ? "en-US" : "ko-KR")} · {t(`gh.card.${game.result}`)}
        {details?.termination && ` · ${t(details.termination)}`}
        {lengthKey ? ` · ${t(lengthKey)}` : null}</span>
      <span>{game.opening_eco} {game.opening_name}</span>
      {gameUrl && <a href={gameUrl} target="_blank" rel="noopener noreferrer">
        {t("gh.card.watchLink")} {platform === "lichess" ? "Lichess" : "Chess.com"}<ExternalLink size={14} />
      </a>}
      {busy && <span role="status">{item.phase === "preview" ? t("review.previewProgress")
        : item.phase === "refining" ? t("review.refineProgress") : t("gh.analyze.queued")}
        {item.totalMoves > 0 && ` (${item.progress}/${item.totalMoves})`}</span>}
      {ready ? <button type="button" disabled={status === "loading"} onClick={review}>{action}</button>
        : <span>{t("ga.page.pgnMissing")}</span>}
    </div>}
  </li>;
}
