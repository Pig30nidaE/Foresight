"use client";

import { memo } from "react";
import Link from "next/link";
import { ChartNoAxesCombined, Import, RefreshCw, Send, Undo2, X } from "lucide-react";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { useTranslation } from "@/shared/lib/i18n";
import type { ArticleDraft, BoardKind, Paper } from "../api";
import { analysisHref, categories, FORUM_BODY_LIMIT, FORUM_TITLE_LIMIT, label, PAPER_LIMITS, topics } from "../lib/forumPaper";
import { moveLabel, noPosition, type Attachment } from "../lib/manuscript";
import type { PgnReplayPosition } from "../lib/forumChess";
import { observeCurrentMove } from "../lib/observeCurrentMove";
import { focusMoveFromKey } from "../lib/moveNavigation";
import styles from "./forum-paper.module.css";

type Props = {
  draft: ArticleDraft;
  paper: Paper;
  positions: PgnReplayPosition[];
  kind: BoardKind;
  setKind: (kind: BoardKind) => void;
  setTitle: (value: string) => void;
  setBody: (value: string) => void;
  changePaper: (changes: Partial<Paper>) => void;
  admin: boolean;
  editing: boolean;
  busy: boolean;
  error: string;
  onOpen: () => void;
  onAttachment: (attachment: Attachment) => void;
  onCancel: () => void;
  onSubmit: () => void;
};

const AttachedMoves = memo(function AttachedMoves({ positions, ply, changePaper }: Pick<Props, "positions" | "changePaper"> & { ply: number }) {
  return <p onKeyDown={event => {
    const next = focusMoveFromKey(event, 1);
    if (next !== undefined) changePaper({ ply: next });
  }}>{positions.map((_, i) => i > 0 && <button type="button" key={i} value={i} tabIndex={i === Math.max(1, ply) ? 0 : -1}
    aria-pressed={i === ply} aria-label={moveLabel(positions, i, true)} ref={i === ply ? observeCurrentMove : undefined}
    className="mr-2 aria-pressed:font-bold aria-pressed:text-chess-accent"
    onClick={() => changePaper({ ply: i })}>{moveLabel(positions, i)}</button>)}</p>;
});

export default function BoardComposer({ draft, paper, positions, kind, setKind, setTitle, setBody, changePaper, admin, editing, busy, error, onOpen, onAttachment, onCancel, onSubmit }: Props) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const attached = Boolean(draft.fen_initial || draft.pgn_text);
  const ply = Math.min(paper.ply ?? positions.length - 1, positions.length - 1);
  const fen = positions[ply].fen;
  const locked = editing && (kind === "notice" || kind === "patch");
  const submitLabel = editing ? t("forum.save") : kind === "question" ? (ko ? "질문 등록" : "Post question") : t("board.submit");
  function choose(next: BoardKind) {
    setKind(next);
    if (next === "notice" || next === "patch") {
      const now = new Date();
      const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
      if (!draft.title || kind === "notice" || kind === "patch") setTitle(t(`board.autoTitle.${next}`).replace("{date}", date));
    }
  }
  return <form className={styles.composeBoard} inert={busy} aria-busy={busy} onSubmit={e => { e.preventDefault(); onSubmit(); }}>
    <header>
      <h1>{editing ? t("forum.edit") : t("board.write.open")}</h1>
      <div className={styles.barGroup}>
        {locked ? label(kind, ko) : <select aria-label={ko ? "분류" : "Category"} value={kind} onChange={e => choose(e.target.value as BoardKind)}>
          {categories.filter(key => key === "question" || key === "free" || (admin && !editing)).map(key => <option key={key} value={key}>{label(key, ko)}</option>)}
        </select>}
        / <select aria-label={ko ? "주제" : "Topic"} value={paper.topic ?? ""} onChange={e => changePaper({ topic: topics.find(topic => topic === e.target.value) ?? null })}>
          <option value="">{ko ? "주제" : "Topic"}</option>
          {topics.map(topic => <option key={topic} value={topic}>{label(topic, ko)}</option>)}
        </select>
      </div>
    </header>
    <textarea required rows={1} className={styles.boardTitle} aria-label={t("board.field.title")} maxLength={FORUM_TITLE_LIMIT} placeholder={t("board.field.title")} value={draft.title} onChange={e => setTitle(e.target.value.replace(/[\n\r]+/g, " "))} />
    <textarea required rows={3} className={styles.boardInput} aria-label={t("board.field.body")} maxLength={FORUM_BODY_LIMIT} placeholder={t("board.field.body")} value={draft.body} onChange={e => setBody(e.target.value)} />
    <div className={styles.attachment}>
      {attached ? <>
        <div><PositionThumbnail fen={fen} /></div>
        <div className="min-w-0 flex-1">
          <input maxLength={PAPER_LIMITS.opening} value={paper.opening} placeholder={ko ? "오프닝" : "Opening"} aria-label={ko ? "오프닝" : "Opening"} onChange={e => changePaper({ opening: e.target.value })} />
          {positions.length > 1 ? <AttachedMoves positions={positions} ply={ply} changePaper={changePaper} />
            : <p>{fen.split(" ")[1] === "w" ? (ko ? "백 차례" : "White to move") : (ko ? "흑 차례" : "Black to move")}</p>}
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.iconButton} aria-label={ko ? "국면 변경" : "Change position"} onClick={onOpen}><RefreshCw size={19} /></button>
          <Link className={styles.iconButton} aria-label={ko ? "분석에서 열기" : "Open in analysis"} href={analysisHref(fen)}><ChartNoAxesCombined size={19} /></Link>
          <button type="button" className={styles.iconButton} aria-label={t("forum.removeBoard")} onClick={() => onAttachment(noPosition)}><X size={17} /></button>
        </div>
      </> : <button type="button" className={styles.button} onClick={onOpen}><Import size={16} />{ko ? "국면 삽입" : "Insert position"}</button>}
    </div>
    {error && <p role="alert" className={styles.error}>{error}</p>}
    <footer>
      <button type="button" className={styles.iconButton} disabled={busy} aria-label={t("settings.cancel")} onClick={onCancel}><Undo2 size={19} /></button>
      <button type="submit" className={styles.send} disabled={busy} aria-label={submitLabel} title={submitLabel}><Send size={21} /></button>
    </footer>
  </form>;
}
