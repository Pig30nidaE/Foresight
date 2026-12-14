"use client";

import { useEffect, useId, useRef, useState, type Dispatch, type FormEventHandler, type ReactNode, type SetStateAction } from "react";
import { Bold, Code2, Grid3X3, Heading2, List, Loader2, Quote } from "lucide-react";

import ForumImageUploadButton from "@/features/community/components/ForumImageUploadButton";
import ForumPostThumbnail from "@/features/community/components/ForumPostThumbnail";
import MarkdownBody from "@/features/community/components/MarkdownBody";
import { FORUM_BODY_LIMIT, FORUM_TITLE_LIMIT } from "@/features/community/lib/forumPaper";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

const formatTools = [
  { icon: Heading2, ko: "소제목", en: "Heading", before: "## ", line: true },
  { icon: Bold, ko: "굵게", en: "Bold", before: "**", after: "**" },
  { icon: List, ko: "목록", en: "List", before: "- ", line: true },
  { icon: Quote, ko: "인용", en: "Quote", before: "> ", line: true },
  { icon: Code2, ko: "수순 표기", en: "Move notation", before: "`", after: "`", example: "1. e4 e5" },
];

type EditorProps = {
  mode: "create" | "edit";
  title: string;
  body: string;
  onTitleChange: (value: string) => void;
  onBodyChange: Dispatch<SetStateAction<string>>;
  onSave: FormEventHandler<HTMLFormElement>;
  onCancel: () => void;
  busy: boolean;
  error: string | null;
  setError: (value: string | null) => void;
  canUpload: boolean;
  boardAttached: boolean;
  boardFen: string | null;
  onBoardOpen: () => void;
  onBoardRemove: () => void;
  boardMoves?: ReactNode;
  boardPreview?: ReactNode;
  thumbnail: string | null;
  onThumbnailChange: (url: string | null) => void;
};

export default function ForumPaperEditor({
  mode, title, body, onTitleChange, onBodyChange, onSave, onCancel, busy, error, setError, canUpload,
  boardAttached, boardFen, onBoardOpen, onBoardRemove, boardMoves, boardPreview, thumbnail, onThumbnailChange,
}: EditorProps) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const [preview, setPreview] = useState(false);
  const [uploadCount, setUploadCount] = useState(0);
  const uploading = uploadCount > 0;
  const titleRef = useRef<HTMLTextAreaElement>(null);
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const titleId = useId();
  const bodyId = useId();
  const contentId = useId();

  useEffect(() => { titleRef.current?.focus(); }, []);

  const writeAtSelection = (before: string, after = "", placeholder = "", line = false) => {
    const field = bodyRef.current;
    if (!field) return;
    const value = field.value;
    const start = line && field.selectionStart > 0
      ? value.lastIndexOf("\n", field.selectionStart - 1) + 1
      : field.selectionStart;
    const end = field.selectionEnd;
    const selection = value.slice(start, end) || placeholder;
    const insertion = line ? before + selection.replaceAll("\n", `\n${before}`) : before + selection + after;
    const next = value.slice(0, start) + insertion + value.slice(end);
    if (next.length > FORUM_BODY_LIMIT) return;
    onBodyChange(next);
    requestAnimationFrame(() => {
      if (bodyRef.current !== field) return;
      field.focus();
      field.setSelectionRange(start + before.length, start + insertion.length - after.length);
    });
  };

  const insertImage = (url: string) => {
    const field = bodyRef.current;
    const alt = ko ? "이미지 설명" : "Image description";
    const escapedUrl = url.replace(/[()\s]/g, (char) => char === "(" ? "%28" : char === ")" ? "%29" : encodeURIComponent(char));
    const image = `![${alt}](${escapedUrl})`;
    const value = field?.value;
    if (!field || value === undefined) return;
    const cursor = field.selectionStart;
    const start = cursor === 0 ? 0 : value.lastIndexOf("\n", cursor - 1) + 1;
    const before = value.slice(0, start);
    const prefix = `${before}${before && !before.endsWith("\n\n") ? "\n" : ""}`;
    const remaining = value.slice(start);
    const next = `${prefix}${image}${remaining ? "\n\n" : "\n"}${remaining}`;
    if (next.length > FORUM_BODY_LIMIT) {
      setError(ko ? "본문은 50,000자까지 입력할 수 있습니다." : "The body can contain up to 50,000 characters.");
      return;
    }
    onBodyChange(next);
    requestAnimationFrame(() => {
      if (bodyRef.current !== field) return;
      field.focus();
      field.setSelectionRange(prefix.length + 2, prefix.length + 2 + alt.length);
    });
  };

  const trackUpload = (active: boolean) => setUploadCount((count) => count + (active ? 1 : -1));
  const uploadUnavailable = canUpload ? undefined : () => setError(ko ? "이미지를 첨부하려면 로그인하세요." : "Sign in to attach an image.");

  return (
    <form onSubmit={(e) => {
      if (busy || uploading) e.preventDefault();
      else onSave(e);
    }} className={styles.editor}>
      {preview ? (
        <h2 className={`${styles.headline} pb-4`}>{title.trim() || t("forum.titleLabel")}</h2>
      ) : (
        <>
          <label className="sr-only" htmlFor={titleId}>{t("forum.titleLabel")}</label>
          <textarea
            ref={titleRef}
            id={titleId}
            className={styles.titleInput}
            placeholder={t("forum.titleLabel")}
            rows={1}
            readOnly={busy}
            maxLength={FORUM_TITLE_LIMIT}
            value={title}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                bodyRef.current?.focus();
              }
            }}
            onChange={(e) => onTitleChange(e.target.value.replace(/[\r\n]+/g, " "))}
          />
        </>
      )}
      <div className={styles.editorBar}>
        <div role="group" aria-label={ko ? "보기" : "View"}>
          <button type="button" className={styles.button} aria-controls={contentId} aria-pressed={!preview} disabled={busy} onClick={() => setPreview(false)}>{t("forum.markdown.edit")}</button>
          <button type="button" className={styles.button} aria-controls={contentId} aria-pressed={preview} disabled={busy || uploading} onClick={() => setPreview(true)}>{t("forum.markdown.preview")}</button>
        </div>
        {!preview && (
          <div role="group" aria-label={ko ? "Markdown 서식" : "Markdown formatting"}>
            {formatTools.map(({ icon: Icon, ko: korean, en, before, after, example, line }) => {
              const label = ko ? korean : en;
              return (
                <button
                  key={en} type="button" className={styles.iconButton} title={label} aria-label={label} disabled={busy}
                  onClick={() => writeAtSelection(before, after, example ?? label, line)}
                >
                  <Icon size={17} aria-hidden />
                </button>
              );
            })}
          </div>
        )}
      </div>
      <div id={contentId}>
        {preview ? (
          <div className={styles.preview} aria-label={t("forum.markdown.preview")}>
            {body.trim() ? <MarkdownBody paper>{body}</MarkdownBody> : <p className="text-chess-muted">{t("forum.body")}</p>}
            {boardPreview}
          </div>
        ) : (
          <>
            <label className="sr-only" htmlFor={bodyId}>{t("forum.body")}</label>
            <textarea
              ref={bodyRef}
              id={bodyId}
              rows={12}
              readOnly={busy}
              className={`${styles.prose} ${styles.bodyInput}`}
              maxLength={FORUM_BODY_LIMIT}
              value={body}
              onChange={(e) => onBodyChange(e.target.value)}
              placeholder={t("forum.body")}
            />
          </>
        )}
      </div>
      {!preview && (
        <>
          <div className={styles.attachments}>
            <button type="button" className={styles.button} onClick={onBoardOpen} disabled={busy}>
              <Grid3X3 size={16} aria-hidden />
              {boardAttached ? (ko ? "보드 편집" : "Edit board") : (ko ? "보드 첨부" : "Attach board")}
            </button>
            {boardAttached && (
              <>
                {boardFen && <span className="relative size-10 overflow-hidden" aria-hidden><ForumPostThumbnail thumbnailFen={boardFen} nonInteractive paper /></span>}
                <button type="button" className={`${styles.button} ${styles.danger}`} onClick={onBoardRemove} disabled={busy}>{t("forum.removeBoard")}</button>
              </>
            )}
            <ForumImageUploadButton className={styles.button} onUploaded={insertImage} onError={setError} onUnavailable={uploadUnavailable} onUploadChange={trackUpload} disabled={busy} />
            <ForumImageUploadButton className={styles.button} onUploaded={onThumbnailChange} onError={setError} onUnavailable={uploadUnavailable} onUploadChange={trackUpload} disabled={busy} label={t("forum.thumbnail.upload")} />
            {thumbnail && (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img className={styles.attachmentThumb} src={thumbnail} alt={t("forum.thumbnail.upload")} />
                <button type="button" className={`${styles.button} ${styles.danger}`} onClick={() => onThumbnailChange(null)} disabled={busy || uploading}>{t("forum.thumbnail.remove")}</button>
              </>
            )}
          </div>
          {boardMoves}
        </>
      )}
      {error && <p className={`${styles.status} ${styles.error}`} role="alert">{error}</p>}
      <div className={styles.actions}>
        <button className={styles.button} type="button" onClick={onCancel} disabled={busy || uploading}>{t("settings.cancel")}</button>
        <button className={styles.primary} type="submit" disabled={busy || uploading}>
          {busy && <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden />}
          {mode === "edit" ? t(busy ? "forum.saving" : "forum.save") : t(busy ? "forum.publishing" : "forum.publishDone")}
        </button>
      </div>
    </form>
  );
}
