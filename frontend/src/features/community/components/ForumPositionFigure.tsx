"use client";

import { useMemo } from "react";

import ForumPgnReplay from "@/features/community/components/ForumPgnReplay";
import ForumPostThumbnail from "@/features/community/components/ForumPostThumbnail";
import { getFinalFenFromPgn, positionsFromPgnText } from "@/features/community/lib/forumChess";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

export default function ForumPositionFigure({
  fen,
  pgn,
  annotations,
  id,
}: {
  fen?: string | null;
  pgn?: string | null;
  annotations?: unknown;
  id?: string;
}) {
  const { t, language } = useTranslation();
  const positions = useMemo(() => pgn ? positionsFromPgnText(pgn) : null, [pgn]);
  const displayFen = useMemo(() => positions ? null : getFinalFenFromPgn(pgn) ?? fen, [positions, pgn, fen]);
  const moves = Boolean(positions);
  const caption = language === "ko"
    ? moves ? "첨부 기보" : displayFen ? "첨부 국면" : "첨부 PGN"
    : moves ? "Annotated game" : displayFen ? "Position diagram" : "Attached PGN";

  if (!pgn?.trim() && !displayFen) return null;

  return (
    <figure id={id} tabIndex={id ? -1 : undefined} className={styles.figure}>
      <figcaption className={styles.figureCaption}>{caption}</figcaption>
      {positions ? (
        <ForumPgnReplay key={pgn} positions={positions} boardAnnotations={annotations} />
      ) : displayFen ? (
        <div className={styles.stillBoard} aria-label={caption} role="img">
          <ForumPostThumbnail thumbnailFen={displayFen} boardAnnotations={annotations} nonInteractive paper />
        </div>
      ) : null}
      {pgn?.trim() && (
        <details className={styles.rawPgn}>
          <summary>{t("forum.replay.rawPgn")}</summary>
          <pre>{pgn.trim()}</pre>
        </details>
      )}
    </figure>
  );
}
