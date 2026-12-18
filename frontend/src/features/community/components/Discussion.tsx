"use client";

import { useMemo, useRef, useState } from "react";
import { Flag, PenLine, Reply, Send, Trash2 } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { formatPostDateTime } from "@/shared/lib/formatLocaleDate";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { createForumComment, deleteForumComment, updateForumComment, updateForumPost, type ForumPostDetail, type ForumCommentItem } from "../api";
import { useCommunityAccount } from "../lib/useCommunityAccount";
import { AuthorNameLink, isForumAdminAuthor } from "./AuthorName";
import styles from "./forum-paper.module.css";

const PAGE_SIZE = 10;
type Props = { post: ForumPostDetail; refresh: () => Promise<void>; report: (id: string) => void };

export default function Discussion({ post, refresh, report }: Props) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const question = post.board_category === "question";
  const account = useCommunityAccount();
  const [sort, setSort] = useState(question ? "accepted" : "old");
  const [requestedPage, setPage] = useState(1);
  const [reply, setReply] = useState<ForumCommentItem>();
  const [body, setBody] = useState("");
  const [edit, setEdit] = useState<Extract<ForumCommentItem, { can_edit: true }>>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const commentRef = useRef<HTMLTextAreaElement>(null);
  const comments = useMemo(() => {
    if (sort === "old") return post.comments;
    const groups = new Map<string, ForumCommentItem[]>();
    for (const comment of post.comments) {
      const key = comment.parent_comment_id || comment.id;
      const group = groups.get(key);
      if (group) group.push(comment); else groups.set(key, [comment]);
    }
    const threads = [...groups.values()];
    if (sort === "new") threads.reverse();
    else if (post.accepted_comment_id) threads.sort(([a], [b]) => Number(b.id === post.accepted_comment_id) - Number(a.id === post.accepted_comment_id));
    return threads.flat();
  }, [post.comments, post.accepted_comment_id, sort]);
  const pageCount = Math.max(1, Math.ceil(comments.length / PAGE_SIZE));
  const page = Math.min(requestedPage, pageCount);
  const placeholder = question ? (ko ? "다른 수순을 제안하세요" : "Suggest a continuation") : t("forum.commentPlaceholder");
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try { await action(); await refresh(); }
    catch (err) { setError(apiErrorDetail(err)); }
    finally { setBusy(false); }
  }
  return <section className={styles.responses} id="forum-comments" tabIndex={-1}>
    <header>
      <h2>{question ? (ko ? "답변" : "Answers") : t("forum.comments")} {post.comment_count}</h2>
      <select value={sort} disabled={busy} aria-label={t("board.sort.label")} onChange={e => { setSort(e.target.value); setPage(1); }}>
        {question && <option value="accepted">{ko ? "채택순" : "Accepted first"}</option>}
        <option value="new">{t("board.sort.new")}</option><option value="old">{t("board.sort.old")}</option>
      </select>
    </header>
    {comments.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map(c => {
      const accepted = post.accepted_comment_id === c.id;
      const author = account.me?.id && account.me.id === post.author.id;
      return <article key={c.id} className={c.parent_comment_id ? "ml-4 border-l border-chess-border pl-4" : undefined}>
        <div className={styles.byline}>
          <AuthorNameLink author={c.author} avatarSize={0} />
          {accepted && <small>{ko ? "채택한 답변" : "Accepted answer"}</small>}
          <time dateTime={c.created_at} className={post.board_category ? "sr-only" : "text-xs font-normal"}>{formatPostDateTime(c.created_at, language)}</time>
          {account.authenticated && edit?.id !== c.id && <div className={styles.actions}>
            {question && author && !c.parent_comment_id && <button type="button" className={styles.button} aria-pressed={accepted} disabled={busy} onClick={() => void run(async () => {
              await updateForumPost(post.id, await account.requireToken(), {
                post_updated_at: post.updated_at, accepted_comment_id: accepted ? null : c.id,
              });
              setPage(1);
            })}>{accepted ? (ko ? "채택 취소" : "Unaccept") : (ko ? "채택" : "Accept")}</button>}
            {!c.parent_comment_id && <button type="button" disabled={busy} className={styles.iconButton} aria-label={t("forum.reply")} title={t("forum.reply")} onClick={() => {
              setEdit(undefined); setReply(c); commentRef.current?.focus();
            }}><Reply size={15} /></button>}
            {c.can_edit && <>
              <button type="button" className={styles.iconButton} aria-label={t("forum.edit")} title={t("forum.edit")} disabled={busy} onClick={() => { setReply(undefined); setEdit(c); }}><PenLine size={14} /></button>
              <button type="button" className={styles.iconButton} aria-label={t("forum.delete")} title={t("forum.delete")} disabled={busy} onClick={() => void run(async () => deleteForumComment(c.id, await account.requireToken(), c.revision))}><Trash2 size={14} /></button>
            </>}
            {account.me?.id && account.me.id !== c.author.id && !isForumAdminAuthor(c.author.role) && <button type="button" aria-label={t("forum.reportShort")} title={t("forum.reportShort")} className={styles.iconButton} onClick={() => report(c.id)}><Flag size={15} /></button>}
          </div>}
        </div>
        {edit?.id === c.id ? <form className={styles.commentForm} onSubmit={e => {
          e.preventDefault();
          void run(async () => { await updateForumComment(c.id, await account.requireToken(), edit.body.trim(), edit.revision); setEdit(undefined); });
        }}>
          <textarea rows={2} aria-label={placeholder} disabled={busy} required maxLength={10000} value={edit.body} onChange={e => setEdit({ ...edit, body: e.target.value })} />
          <button type="submit" disabled={busy || !edit.body.trim()} className={styles.button}>{t("forum.save")}</button>
          <button type="button" disabled={busy} className={styles.button} onClick={() => setEdit(undefined)}>{t("settings.cancel")}</button>
        </form> : <p>{c.body}</p>}
      </article>;
    })}
    {pageCount > 1 && <div className={`${styles.actions} justify-center text-sm`}>
      <button type="button" className={styles.button} disabled={busy || page === 1} onClick={() => setPage(page - 1)}>{t("forum.pagination.prev")}</button>
      {page} / {pageCount}
      <button type="button" className={styles.button} disabled={busy || page === pageCount} onClick={() => setPage(page + 1)}>{t("forum.pagination.next")}</button>
    </div>}
    {error && <p role="alert" className={styles.error}>{error}</p>}
    {reply && <div className={styles.status}>
      {t("forum.replyingTo").replace("{name}", reply.author.display_name)}
      <button type="button" className={styles.button} disabled={busy} onClick={() => setReply(undefined)}>{t("forum.cancelReply")}</button>
    </div>}
    <form className={styles.commentForm} onSubmit={e => {
      e.preventDefault();
      if (!body.trim()) return;
      void run(async () => {
        const token = account.authenticated ? await account.requireToken() : null;
        await createForumComment(post.id, token, { body: body.trim(), parent_comment_id: reply?.id });
        if (!reply) setPage(sort === "new" ? 1 : Math.ceil((comments.length + 1) / PAGE_SIZE));
        setBody(""); setReply(undefined);
      });
    }}>
      <textarea ref={commentRef} rows={1} aria-label={placeholder} placeholder={placeholder} disabled={account.status === "loading" || busy} required maxLength={10000} value={body} onChange={e => setBody(e.target.value)} />
      <button type="submit" aria-label={t("forum.commentPost")} disabled={busy || account.status === "loading"} className={styles.iconButton}><Send size={20} strokeWidth={2.5} /></button>
    </form>
  </section>;
}
