"use client";

import { useEffect, useState } from "react";
import { isAxiosError } from "axios";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notFound, useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowLeft, Bookmark, Flag, Heart, List, MessageSquare, PenLine, Share2, Trash2 } from "lucide-react";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { useTranslation } from "@/shared/lib/i18n";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import ShareDialog from "@/features/user-profile/ShareDialog";
import { bookmarkArticle, createForumReport, deleteForumPost, deleteSavedArticle, getForumPostDetail, likeForumPost, unlikeForumPost, type CreateForumReportPayload } from "../api";
import { label, shortDate } from "../lib/forumPaper";
import { useCommunityAccount } from "../lib/useCommunityAccount";
import { refreshPublishedPosts, refreshSavedArticles } from "../lib/refreshPublishedPosts";
import { AuthorNameLink, isForumAdminAuthor } from "../components/AuthorName";
import { ReportModal } from "../components/ReportModal";
import { PaperBadge } from "../components/ForumIndexEntry";
import ArticleSpread from "../components/ArticleSpread";
import CommunityDialog from "../components/CommunityDialog";
import Discussion from "../components/Discussion";
import ForumPositionFigure from "../components/ForumPositionFigure";
import CommunityLoading from "../components/CommunityLoading";
import styles from "../components/forum-paper.module.css";

const PostComposer = dynamic(() => import("../components/PostComposer"), { loading: CommunityLoading });

export default function PostDetailPage() {
  const { postId } = useParams<{ postId: string }>();
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const client = useQueryClient();
  const board = path.startsWith("/board/");
  const base = board ? "/board" : "/forum";
  const account = useCommunityAccount();
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [share, setShare] = useState(false);
  const [save, setSave] = useState(false);
  const [report, setReport] = useState<Omit<CreateForumReportPayload, "reason">>();
  const detail = useQuery({
    queryKey: ["community", "post", postId, account.identity],
    enabled: account.status !== "loading",
    queryFn: async ({ signal }) => getForumPostDetail(postId, signal, account.authenticated ? await account.requireToken() : undefined),
    gcTime: 0, refetchOnWindowFocus: false, retry: false,
  });
  const change = useMutation({
    mutationFn: async ({ action, deleted }: { action: (token: string) => Promise<void>; deleted: boolean }) => {
      await action(await account.requireToken());
      if (deleted) refreshPublishedPosts(client, board, true);
      else await refresh();
    },
    onError: (err) => setError(apiErrorDetail(err)),
  });
  const busy = change.isPending || (change.isSuccess && change.variables.deleted);
  const status = isAxiosError(detail.error) ? detail.error.response?.status : undefined;
  const post = status === 401 || status === 403 || status === 404 || status === 410 ? undefined : detail.data;
  const readError = detail.error && <>
    <span role="alert" className={styles.error}>{apiErrorDetail(detail.error)}</span>
    <button className={styles.button} type="button" disabled={detail.isFetching} onClick={() => void detail.refetch()}>{ko ? "다시 시도" : "Retry"}</button>
  </>;
  const redirect = !board && post?.board_category ? forumPostHref(post) : null;
  useEffect(() => { if (redirect) router.replace(redirect); }, [redirect, router]);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 4500);
    return () => clearTimeout(timer);
  }, [message]);
  if (!post || redirect) return <div className={styles.status}>
    <Link href={base}>{t(board ? "forum.backToBoard" : "forum.backToForum")}</Link>
    {readError || <span role="status">{t("forum.loadingShort")}</span>}
  </div>;
  if (board && !post.board_category) notFound();
  const href = forumPostHref(post);
  if (params.get("edit") === "1" && post.can_edit) return <PostComposer board={board} initial={post} onClose={() => router.replace(href)} />;

  async function refresh() {
    await client.invalidateQueries({ queryKey: ["community", "post", postId, account.identity] });
    void client.invalidateQueries({ queryKey: ["community", board ? "board" : "forum"] });
  }
  function mutate(action: (token: string) => Promise<void>, deleted = false) {
    if (busy) return;
    setError("");
    change.mutate({ action, deleted }, { onSuccess: () => { if (deleted) router.replace(base); } });
  }
  const likeLabel = t(post.liked_by_me ? "forum.aria.unlikeCount" : "forum.aria.likeCount").replace("{n}", String(post.like_count));
  const actions = <div className={styles.actions}>
    <button type="button" className={styles.iconButton} disabled={busy || !account.authenticated} aria-pressed={post.liked_by_me} aria-label={likeLabel} title={likeLabel} onClick={() => void mutate(token => (post.liked_by_me ? unlikeForumPost : likeForumPost)(post.id, token))}>
      <Heart size={16} fill={post.liked_by_me ? "currentColor" : "none"} />{post.like_count}
    </button>
    {!board && <a href="#forum-comments" className={styles.iconButton} aria-label={t("forum.aria.comments").replace("{n}", String(post.comment_count))}><MessageSquare size={16} />{post.comment_count}</a>}
    {post.can_edit && <>
      <Link className={styles.iconButton} href={`${href}?edit=1`} title={t("forum.edit")} aria-label={t("forum.edit")}><PenLine size={19} /></Link>
      <button type="button" className={styles.iconButton} disabled={busy} aria-label={t("forum.deletePost")} title={t("forum.deletePost")} onClick={() => {
        if (window.confirm(t("forum.deletePostConfirm"))) void mutate(token => deleteForumPost(post.id, token, post.updated_at), true);
      }}><Trash2 size={16} /></button>
    </>}
    {account.me?.id && account.me.id !== post.author.id && !isForumAdminAuthor(post.author.role) && <button type="button" className={styles.iconButton} disabled={busy} aria-label={t("forum.reportShort")} title={t("forum.reportShort")} onClick={() => setReport({ post_id: post.id })}><Flag size={16} /></button>}
  </div>;
  const discussion = <Discussion post={post} report={id => setReport({ comment_id: id })} refresh={refresh} />;
  return <>
    {message && <p role="status" className={styles.status}>{message}</p>}
    {error && !save && <p role="alert" className={styles.error}>{error}</p>}
    {readError && <div className={styles.status}>{readError}</div>}
    {post.board_category ? <section className={styles.thread}>
      <header className={styles.threadTools}>
        <Link href="/board" className={styles.iconButton} aria-label={t("forum.backToBoard")} title={t("forum.backToBoard")}><List size={20} /></Link>
        {actions}<span>{label(post.board_category, ko)}</span>
      </header>
      <div className={post.fen_initial || post.pgn_text ? styles.threadColumns : undefined}>
        <ForumPositionFigure board published fen={post.fen_initial} pgn={post.pgn_text} annotations={post.board_annotations} paper={post.paper} />
        <article className={styles.threadBody}>
          <h1>{post.title}</h1>
          <div className={styles.byline}><AuthorNameLink author={post.author} avatarSize={0} /><time dateTime={post.created_at}>{shortDate(post.created_at)}</time></div>
          <p>{post.body}</p>
          {discussion}
        </article>
      </div>
    </section> : <>
      <header className={styles.bar}>
        <div className={styles.barGroup}>
          <Link href="/forum" className={styles.button}><ArrowLeft size={16} />{ko ? "목록" : "List"}</Link><i aria-hidden />
          <PaperBadge kind={post.paper?.kind} />{post.paper?.topic && label(post.paper.topic, ko)}
        </div>
        <div className={styles.barGroup}>
          <button type="button" className={styles.button} aria-pressed={Boolean(post.bookmark_id)} onClick={() => { setError(""); setSave(true); }}><Bookmark size={16} fill={post.bookmark_id ? "currentColor" : "none"} />{post.bookmark_id ? (ko ? "저장됨" : "Saved") : t("forum.save")}</button>
          <button type="button" className={styles.button} onClick={() => setShare(true)}><Share2 size={16} />{ko ? "공유" : "Share"}</button>
        </div>
      </header>
      <ArticleSpread article={post} />
      <div className={styles.discussion}>{actions}{discussion}</div>
      {share && <ShareDialog href={href} title={post.title} editHref={post.can_edit ? `${href}?edit=1` : undefined} onClose={() => setShare(false)} />}
      {save && <CommunityDialog title={ko ? "내 연구에 저장" : "Save to My studies"} onClose={() => { if (!busy) setSave(false); }}>
        <strong>{post.title}</strong>
        <p>{ko ? "비공개" : "Private"}</p>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        <footer>
          <Link href="/mypage?tab=studies" className={styles.button}>{ko ? "내 연구" : "My studies"}</Link>
          {account.authenticated ? <button type="button" disabled={busy} className={styles.primary} onClick={() => void mutate(async token => {
            if (post.bookmark_id) await deleteSavedArticle(token, post.bookmark_id); else await bookmarkArticle(token, post.id);
            void refreshSavedArticles(client);
            setSave(false);
          })}>{post.bookmark_id ? (ko ? "저장 취소" : "Remove") : t("forum.save")}</button> : <Link className={styles.primary} href={`/auth/signin?callbackUrl=${encodeURIComponent(href)}`}>{ko ? "로그인" : "Sign in"}</Link>}
        </footer>
      </CommunityDialog>}
    </>}
    {report && <ReportModal title={t(report.post_id ? "forum.reportPostTitle" : "forum.reportCommentTitle")} onClose={() => setReport(undefined)} onSubmit={async reason => {
      await createForumReport(await account.requireToken(), { ...report, reason });
      setMessage(t("forum.reportSubmitted"));
      await refresh();
    }} />}
  </>;
}
