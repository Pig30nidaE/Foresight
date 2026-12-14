"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Grid3X3, Heart, Loader2, MessageCircle } from "lucide-react";
import { notFound, useParams, usePathname, useRouter } from "next/navigation";
import { useSession } from "next-auth/react";

import ForumBoardEditOverlay from "@/features/community/components/ForumBoardEditOverlay";
import ForumPaperEditor from "@/features/community/components/ForumPaperEditor";
import ForumPositionFigure from "@/features/community/components/ForumPositionFigure";
import ForumRecordedMoveChips from "@/features/community/components/ForumRecordedMoveChips";
import {
  createForumComment,
  createForumReport,
  deleteForumComment,
  deleteForumPost,
  getForumPostDetail,
  getMeSummary,
  likeForumPost,
  unlikeForumPost,
  updateForumComment,
  updateForumPost,
  type ForumCommentItem,
} from "@/features/community/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import {
  buildPgnFromStartAndUcis,
  DEFAULT_START_FEN,
  extractFenFromPgnHeaders,
  fenAfterUcis,
  getFinalFenFromPgn,
  normalizeFenForDisplay,
  positionsFromPgnText,
  sanListFromStartAndUcis,
  startFenMatchingPgnUcis,
  ucisFromPgnText,
} from "@/features/community/lib/forumChess";
import {
  boardAnnotationsToPayload,
  emptyBoardAnnotations,
  normalizeBoardAnnotationsFromApi,
  pruneAnnotationsBeyondPly,
  type BoardAnnotations,
} from "@/features/community/lib/forumBoardAnnotations";
import { AuthorNameLink, isForumAdminAuthor } from "@/features/community/components/AuthorName";
import { PixelHeartGlyph } from "@/shared/components/ui/PixelGlyphs";
import {
  freeDetailBadgeClass,
  noticeDetailBadgeClass,
  patchDetailBadgeClass,
} from "@/features/community/components/boardPostBadges";
import { ReportModal } from "@/features/community/components/ReportModal";
import MarkdownBody from "@/features/community/components/MarkdownBody";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { useTranslation } from "@/shared/lib/i18n";
import { formatPostDateTime } from "@/shared/lib/formatLocaleDate";
import { FORUM_TITLE_LIMIT } from "@/features/community/lib/forumPaper";
import styles from "@/features/community/components/forum-paper.module.css";

type EditChessSnapshot = {
  pgnText: string | null;
  fenInitial: string | null;
  finalFenNorm: string | null;
  recordStart: string;
  moves: string[];
};

const inputClass =
  "w-full pixel-input px-4 py-3 text-sm text-chess-primary placeholder:text-chess-muted/70 dark:bg-chess-elevated/50";

export default function ForumPostDetailPage() {
  const COMMENT_PAGE_SIZE = 10;
  const params = useParams<{ postId: string }>();
  const postId = params?.postId;
  const router = useRouter();
  const pathname = usePathname();
  const isBoardPath = pathname?.startsWith("/board");
  const listBasePath = isBoardPath ? "/board" : "/forum";
  const { status } = useSession();
  const sessionLoading = status === "loading";
  const [actionError, setError] = useState<string | null>(null);
  const [commentBody, setCommentBody] = useState("");
  const [editing, setEditing] = useState(false);
  const [editThumbnail, setEditThumbnail] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editFen, setEditFen] = useState(DEFAULT_START_FEN);
  const [editBoardAnnotations, setEditBoardAnnotations] = useState<BoardAnnotations>(() =>
    emptyBoardAnnotations()
  );
  const [editRecordMoves, setEditRecordMoves] = useState(false);
  const [editMoveUcis, setEditMoveUcis] = useState<string[]>([]);
  const [editRecordStartFen, setEditRecordStartFen] = useState(DEFAULT_START_FEN);
  const [editChessSnapshot, setEditChessSnapshot] = useState<EditChessSnapshot | null>(null);
  const [chessImported, setChessImported] = useState(false);
  const [boardOverlayOpen, setBoardOverlayOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [myUserId, setMyUserId] = useState<string | null>(null);
  const [editingCommentId, setEditingCommentId] = useState<string | null>(null);
  const [editCommentBody, setEditCommentBody] = useState("");
  const [reportOpen, setReportOpen] = useState(false);
  const [reportTarget, setReportTarget] = useState<"post" | { type: "comment"; id: string } | null>(null);
  const [reportBusy, setReportBusy] = useState(false);
  const [reportSubmittedFlash, setReportSubmittedFlash] = useState(false);
  const [requestedPage, setCommentPage] = useState(1);
  const [replyingTo, setReplyingTo] = useState<ForumCommentItem | null>(null);
  const reportFlashTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const articleTitleRef = useRef<HTMLHeadingElement>(null);
  const commentRef = useRef<HTMLTextAreaElement>(null);
  const { t, language } = useTranslation();
  const forumSession = isBoardPath ? null : status;
  const detail = useQuery({
    queryKey: ["community", "post", postId, forumSession],
    enabled: Boolean(postId) && forumSession !== "loading",
    queryFn: async () => {
      const token = forumSession === "unauthenticated" ? null : await getBackendJwt();
      return getForumPostDetail(postId, token ?? undefined);
    },
    gcTime: 0,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const boardRedirect = !isBoardPath && detail.data?.board_category
    ? `/board/${detail.data.public_id || detail.data.id}` : null;
  useEffect(() => {
    if (boardRedirect) router.replace(boardRedirect);
  }, [boardRedirect, router]);

  const post = boardRedirect ? null : detail.data;
  const loading = detail.isPending || detail.isFetching || Boolean(boardRedirect);
  const loadError = detail.error as { response?: { data?: { detail?: string } } } | null;
  const error = actionError ?? (loadError && (loadError.response?.data?.detail ?? t("forum.error.loadPost")));
  const load = () => {
    setError(null);
    return detail.refetch();
  };

  const editPeekFen = useMemo(() => editRecordMoves
    ? fenAfterUcis(editRecordStartFen, editMoveUcis) ?? editRecordStartFen
    : editFen, [editRecordMoves, editRecordStartFen, editMoveUcis, editFen]);

  const editAttachment = useMemo(() => {
    if (!chessImported) return { pgn: null, fen: null, invalid: false };
    if (
      editChessSnapshot &&
      editRecordStartFen === editChessSnapshot.recordStart &&
      editMoveUcis.length === editChessSnapshot.moves.length &&
      editMoveUcis.every((move, i) => move === editChessSnapshot.moves[i]) &&
      normalizeFenForDisplay(editPeekFen) === editChessSnapshot.finalFenNorm
    ) return { pgn: editChessSnapshot.pgnText, fen: editChessSnapshot.fenInitial, invalid: false };
    if (editMoveUcis.length) {
      const pgn = buildPgnFromStartAndUcis(editRecordStartFen, editMoveUcis);
      return { pgn, fen: editRecordStartFen.trim() || null, invalid: !pgn };
    }
    return { pgn: null, fen: editPeekFen.trim() || null, invalid: false };
  }, [chessImported, editChessSnapshot, editRecordStartFen, editMoveUcis, editPeekFen]);
  const editAnnotationPayload = useMemo(() => boardAnnotationsToPayload(editBoardAnnotations), [editBoardAnnotations]);

  const editSanList = useMemo(
    () => sanListFromStartAndUcis(editRecordStartFen, editMoveUcis),
    [editRecordStartFen, editMoveUcis]
  );

  const getRequiredToken = async () => {
    const token = await getBackendJwt();
    if (!token) {
      router.push("/api/auth/signin?callbackUrl=%2Fpost-login");
      throw new Error(t("forum.error.loginRequired"));
    }
    return token;
  };

  useEffect(() => {
    const loadMe = async () => {
      if (status !== "authenticated") {
        setMyUserId(null);
        return;
      }
      try {
        const token = await getBackendJwt();
        if (!token) return;
        const data = await getMeSummary(token);
        setMyUserId((data?.id as string | undefined) ?? null);
      } catch {
        setMyUserId(null);
      }
    };
    void loadMe();
  }, [status]);

  useEffect(() => {
    return () => {
      if (reportFlashTimerRef.current) clearTimeout(reportFlashTimerRef.current);
    };
  }, []);

  if (isBoardPath && post && !post.board_category) notFound();

  const comments = post?.comments ?? [];
  const commentsPageCount = Math.max(1, Math.ceil(comments.length / COMMENT_PAGE_SIZE));
  const commentPage = Math.min(requestedPage, commentsPageCount);
  const pagedComments = comments.slice((commentPage - 1) * COMMENT_PAGE_SIZE, commentPage * COMMENT_PAGE_SIZE);

  const onToggleLike = async () => {
    if (!post) return;
    setBusy(true);
    try {
      const token = await getRequiredToken();
      if (post.liked_by_me) {
        await unlikeForumPost(post.id, token);
      } else {
        await likeForumPost(post.id, token);
      }
      await load();
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      setError(err?.response?.data?.detail ?? t("forum.error.likeFailed"));
    } finally {
      setBusy(false);
    }
  };

  const onAddComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!post || (!post.board_category && (busy || sessionLoading))) return;
    setBusy(true);
    try {
      const token = !post.board_category && status === "unauthenticated" ? null : await getBackendJwt();
      if (!post.board_category && status === "authenticated" && !token) {
        setError(t("forum.error.backendJwt"));
        return;
      }
      await createForumComment(post.id, token, {
        body: commentBody,
        ...(replyingTo ? { parent_comment_id: replyingTo.id } : {}),
      });
      setCommentBody("");
      setReplyingTo(null);
      setCommentPage(1);
      await load();
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      setError(err?.response?.data?.detail ?? t("forum.error.commentCreateFailed"));
    } finally {
      setBusy(false);
    }
  };

  const onDeleteComment = async (commentId: string) => {
    setBusy(true);
    try {
      const token = await getRequiredToken();
      await deleteForumComment(commentId, token);
      setCommentPage(1);
      await load();
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      setError(err?.response?.data?.detail ?? t("forum.error.commentDeleteFailed"));
    } finally {
      setBusy(false);
    }
  };

  const beginEditComment = (c: ForumCommentItem) => {
    setReplyingTo(null);
    setEditingCommentId(c.id);
    setEditCommentBody(c.body);
  };

  const cancelEditComment = () => {
    setEditingCommentId(null);
    setEditCommentBody("");
  };

  const onSaveComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingCommentId) return;
    setBusy(true);
    try {
      const token = await getRequiredToken();
      await updateForumComment(editingCommentId, token, editCommentBody);
      cancelEditComment();
      await load();
    } catch (e: unknown) {
      setError(apiErrorDetail(e));
    } finally {
      setBusy(false);
    }
  };

  const openReportPost = () => {
    setReportTarget("post");
    setReportOpen(true);
  };

  const openReportComment = (commentId: string) => {
    setReportTarget({ type: "comment", id: commentId });
    setReportOpen(true);
  };

  const onReportSubmit = async (reason: string) => {
    if (!post || !reportTarget) return;
    setReportBusy(true);
    setError(null);
    try {
      const token = await getRequiredToken();
      const body =
        reportTarget === "post"
          ? { post_id: post.id, comment_id: undefined, reason }
          : { post_id: undefined, comment_id: reportTarget.id, reason };
      await createForumReport(token, body);
      setReportOpen(false);
      setReportTarget(null);
      setReportSubmittedFlash(true);
      if (reportFlashTimerRef.current) clearTimeout(reportFlashTimerRef.current);
      reportFlashTimerRef.current = setTimeout(() => {
        reportFlashTimerRef.current = null;
        setReportSubmittedFlash(false);
      }, 4500);
      await load();
    } catch (e: unknown) {
      setError(apiErrorDetail(e));
      throw e;
    } finally {
      setReportBusy(false);
    }
  };

  const onOverlayBoardFen = (f: string) => {
    setEditFen(f);
  };

  const beginEdit = () => {
    if (!post) return;
    if (!isBoardPath) setError(null);
    setEditTitle(post.title);
    setEditBody(post.body);
    setEditThumbnail(post.thumbnail_image_url ?? null);
    if (post.board_category) {
      setEditFen(DEFAULT_START_FEN);
      setChessImported(false);
      setEditChessSnapshot(null);
      setEditBoardAnnotations(emptyBoardAnnotations());
      setEditRecordMoves(false);
      setEditMoveUcis([]);
      setEditRecordStartFen(DEFAULT_START_FEN);
    } else {
      const editorFen = getFinalFenFromPgn(post.pgn_text) ?? post.fen_initial?.trim() ?? DEFAULT_START_FEN;
      const finalNorm = normalizeFenForDisplay(editorFen);
      const pgnTrim = post.pgn_text?.trim() ?? "";
      const existingUcis = pgnTrim ? ucisFromPgnText(pgnTrim) ?? [] : [];
      const pgnAlignedStart =
        pgnTrim && existingUcis.length > 0 ? startFenMatchingPgnUcis(pgnTrim) : null;
      const gameStart =
        (pgnAlignedStart && (normalizeFenForDisplay(pgnAlignedStart) ?? pgnAlignedStart)) ||
        post.fen_initial?.trim() ||
        (pgnTrim ? extractFenFromPgnHeaders(pgnTrim) : null) ||
        (pgnTrim ? positionsFromPgnText(pgnTrim)?.[0]?.fen : null) ||
        finalNorm ||
        DEFAULT_START_FEN;

      setEditChessSnapshot({
        pgnText: pgnTrim ? post.pgn_text : null,
        fenInitial: post.fen_initial?.trim() ? post.fen_initial : null,
        finalFenNorm: finalNorm,
        recordStart: gameStart,
        moves: existingUcis,
      });
      setEditBoardAnnotations(normalizeBoardAnnotationsFromApi(post.board_annotations));
      setEditRecordMoves(false);
      setEditMoveUcis(existingUcis);
      setEditRecordStartFen(gameStart);
      setEditFen(editorFen);
      setChessImported(Boolean(post.pgn_text?.trim() || post.fen_initial?.trim()));
    }
    setBoardOverlayOpen(false);
    setEditing(true);
  };

  const cancelEdit = () => {
    setEditing(false);
    setBoardOverlayOpen(false);
    if (!isBoardPath) {
      setError(null);
      requestAnimationFrame(() => articleTitleRef.current?.focus());
    }
  };

  const onUpdatePost = async (e: FormEvent) => {
    e.preventDefault();
    if (!post) return;
    if (!editTitle.trim() || !editBody.trim()) {
      setError(t("forum.error.titleBodyRequired"));
      return;
    }
    if (editTitle.trim().length > FORUM_TITLE_LIMIT) {
      setError(t("forum.error.titleTooLong"));
      return;
    }
    if (!post.board_category && editAttachment.invalid) {
      setError(t("forum.error.pgnBuildFailed"));
      return;
    }
    setBusy(true);
    try {
      const token = await getRequiredToken();
      if (post.board_category) {
        await updateForumPost(post.id, token, {
          title: editTitle.trim(),
          body: editBody,
          pgn_text: "",
          fen_initial: "",
        });
      } else {
        await updateForumPost(post.id, token, {
          title: editTitle.trim(),
          body: editBody,
          pgn_text: editAttachment.pgn,
          fen_initial: editAttachment.fen,
          board_annotations: chessImported ? editAnnotationPayload : null,
          thumbnail_image_url: editThumbnail,
        });
      }
      await load();
      setEditing(false);
      setBoardOverlayOpen(false);
      if (!isBoardPath) requestAnimationFrame(() => articleTitleRef.current?.focus());
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      setError(err?.response?.data?.detail ?? t("forum.error.updateFailed"));
    } finally {
      setBusy(false);
    }
  };

  const importBoard = () => {
    setChessImported(true);
    setBoardOverlayOpen(true);
    setEditRecordMoves(false);
    setEditMoveUcis([]);
    setEditRecordStartFen(editFen);
    setEditBoardAnnotations(emptyBoardAnnotations());
  };

  const removeBoard = () => {
    setChessImported(false);
    setBoardOverlayOpen(false);
    setEditFen(DEFAULT_START_FEN);
    setEditBoardAnnotations(emptyBoardAnnotations());
    setEditRecordMoves(false);
    setEditMoveUcis([]);
    setEditRecordStartFen(DEFAULT_START_FEN);
    setEditChessSnapshot(null);
  };

  const onDeletePost = async () => {
    if (!post) return;
    if (!window.confirm(t("forum.deletePostConfirm"))) return;
    setBusy(true);
    try {
      const token = await getRequiredToken();
      await deleteForumPost(post.id, token);
      router.push(post.board_category ? "/board" : listBasePath);
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      setError(err?.response?.data?.detail ?? t("forum.error.deleteFailed"));
    } finally {
      setBusy(false);
    }
  };

  const hasAttachment = Boolean(post?.fen_initial?.trim() || post?.pgn_text?.trim());
  const postActions = post && (
    <div className={isBoardPath ? "mt-4 flex flex-wrap items-center gap-2" : `${styles.actions} !justify-start`}>
      <button
        type="button"
        disabled={busy || sessionLoading || status !== "authenticated"}
        onClick={onToggleLike}
        aria-pressed={isBoardPath ? undefined : post.liked_by_me}
        aria-label={t(post.liked_by_me ? "forum.aria.unlikeCount" : "forum.aria.likeCount").replace("{n}", String(post.like_count))}
        className={isBoardPath ? "font-pixel pixel-btn px-3 py-2 text-sm tabular-nums disabled:opacity-50 inline-flex items-center gap-1.5" : `${styles.button} tabular-nums`}
      >
        {isBoardPath ? <PixelHeartGlyph className="text-red-500 dark:text-red-400" size={15} /> : <Heart size={16} aria-hidden fill={post.liked_by_me ? "currentColor" : "none"} />}
        {post.like_count}
      </button>
      {!isBoardPath && <a href="#forum-comments" className={styles.button} aria-label={t("forum.aria.comments").replace("{n}", String(post.comment_count))}><MessageCircle size={16} aria-hidden />{post.comment_count}</a>}
      {post.can_edit && (
        <>
          <button type="button" onClick={beginEdit} disabled={isBoardPath ? undefined : busy || sessionLoading} className={isBoardPath ? "font-pixel pixel-btn px-3 py-2 text-sm" : styles.button}>{t("forum.edit")}</button>
          <button type="button" onClick={onDeletePost} disabled={isBoardPath ? undefined : busy || sessionLoading} className={isBoardPath ? "font-pixel pixel-btn border-red-500/60 px-3 py-2 text-sm text-red-500" : `${styles.button} ${styles.danger}`}>{t("forum.delete")}</button>
        </>
      )}
      {status === "authenticated" && myUserId && post.author.id !== myUserId && !isForumAdminAuthor(post.author.role) && (
        <button type="button" onClick={openReportPost} className={isBoardPath ? "font-pixel pixel-btn px-3 py-2 text-sm text-chess-muted" : styles.button}>{t("forum.reportShort")}</button>
      )}
    </div>
  );

  return (
    <section className={isBoardPath ? "mx-auto w-full max-w-3xl space-y-4" : styles.paper}>
      <div>
        <Link
          href={post?.board_category ? "/board" : listBasePath}
          className={isBoardPath ? "text-sm text-chess-accent hover:underline" : styles.crumb}
        >
          {post?.board_category ? t("forum.backToBoard") : t("forum.backToForum")}
        </Link>
      </div>
      {loading && (isBoardPath || !post) && <p role={isBoardPath ? undefined : "status"} className={isBoardPath ? "text-chess-muted" : styles.status}>{t("forum.loadingShort")}</p>}
      {error && (isBoardPath || !editing) && (
        <div className={isBoardPath ? undefined : styles.status}>
          <p role={isBoardPath ? undefined : "alert"} className={isBoardPath ? "text-red-500" : styles.error}>{error}</p>
          {!isBoardPath && !post && <button type="button" className={styles.button} onClick={() => void load()}>{language === "ko" ? "다시 시도" : "Retry"}</button>}
        </div>
      )}
      {post && (
        <>
          {reportSubmittedFlash && (
            <div
              className={isBoardPath ? "pixel-frame border-chess-win/35 bg-chess-win/10 px-4 py-3 text-sm text-chess-primary dark:text-chess-primary" : `${styles.status} !text-chess-win`}
              role="status"
            >
              {t("forum.reportSubmitted")}
            </div>
          )}
          {editing && !post.board_category ? (
            <>
              <h1 className={`${styles.kicker} mb-2`}>{t("forum.edit")}</h1>
              <ForumPaperEditor
                mode="edit" title={editTitle} body={editBody} onTitleChange={setEditTitle} onBodyChange={setEditBody}
                onCancel={cancelEdit} onSave={onUpdatePost} busy={busy} error={error} setError={setError}
                canUpload={status === "authenticated"} boardAttached={chessImported} boardFen={editPeekFen}
                onBoardOpen={() => { if (chessImported) setBoardOverlayOpen(true); else importBoard(); }}
                onBoardRemove={removeBoard} thumbnail={editThumbnail} onThumbnailChange={setEditThumbnail}
                boardPreview={chessImported && <ForumPositionFigure fen={editAttachment.fen} pgn={editAttachment.pgn} annotations={editAnnotationPayload} />}
                boardMoves={chessImported && editMoveUcis.length > 0 && (
                  <ForumRecordedMoveChips sanList={editSanList} active={editRecordMoves} onDeleteFromChipIndex={(keep) => {
                    const remaining = editMoveUcis.slice(0, keep);
                    setEditMoveUcis(remaining);
                    setEditBoardAnnotations((a) => pruneAnnotationsBeyondPly(a, keep === 0 ? -1 : keep));
                    const next = fenAfterUcis(editRecordStartFen, remaining);
                    if (next) setEditFen(next);
                  }} />
                )}
              />
            </>
          ) : editing ? (
            <form
              onSubmit={onUpdatePost}
              className="overflow-hidden pixel-frame bg-chess-surface/80 dark:bg-chess-surface/35"
            >
              <div className="border-b border-chess-border/50 bg-chess-elevated/25 px-5 py-4 dark:bg-chess-elevated/20">
                <p className="text-xs font-medium uppercase tracking-wider text-chess-muted">{t("forum.titleLabel")}</p>
                <input
                  type="text"
                  required
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  maxLength={FORUM_TITLE_LIMIT}
                  className={`mt-2 ${inputClass} text-base font-medium leading-relaxed [overflow-wrap:anywhere]`}
                />
              </div>

              <div className="space-y-4 px-5 py-5">
                <div>
                  <label htmlFor="forum-edit-body" className="text-xs font-medium uppercase tracking-wider text-chess-muted">
                    {t("forum.body")}
                  </label>
                  <textarea
                    id="forum-edit-body"
                    required
                    rows={12}
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                    className={`mt-2 ${inputClass} min-h-[10rem] resize-y break-words leading-relaxed [overflow-wrap:anywhere]`}
                  />
                </div>
              </div>

              <div className="flex flex-col-reverse gap-3 border-t border-chess-border/50 bg-chess-surface/40 px-5 py-4 sm:flex-row sm:justify-end dark:bg-chess-elevated/15">
                <button
                  type="button"
                  onClick={cancelEdit}
                  className="font-pixel pixel-btn px-5 py-3 text-sm font-medium text-chess-primary hover:bg-chess-elevated/50"
                >
                  {t("settings.cancel")}
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="font-pixel pixel-btn inline-flex items-center justify-center gap-2 bg-chess-accent px-6 py-3 text-sm font-semibold text-white border-chess-accent enabled:hover:brightness-105 disabled:opacity-50"
                >
                  {busy ? (
                    <>
                      <Loader2 className="size-4 animate-spin" aria-hidden />
                      {t("forum.saving")}
                    </>
                  ) : (
                    t("forum.save")
                  )}
                </button>
              </div>
            </form>
          ) : !post.board_category ? (
            <article>
              <header className={styles.articleHeader}>
                <h1 ref={articleTitleRef} tabIndex={-1} className={styles.headline}>{post.title}</h1>
                <div className={styles.byline}>
                  <AuthorNameLink author={post.author} avatarSize={28} className="font-semibold" />
                  <time dateTime={post.created_at}>{formatPostDateTime(post.created_at, language)}</time>
                  {hasAttachment && (
                    <a className={`${styles.positionLink} inline-flex items-center gap-1`} href="#forum-position">
                      <Grid3X3 size={14} aria-hidden />{language === "ko" ? "보드·기보" : "Board & moves"}
                    </a>
                  )}
                </div>
              </header>
              <MarkdownBody paper className={styles.articleBody}>{post.body}</MarkdownBody>
              {hasAttachment && <ForumPositionFigure id="forum-position" fen={post.fen_initial} pgn={post.pgn_text} annotations={post.board_annotations} />}
              {postActions}
            </article>
          ) : (
            <article className="pixel-frame p-4">
              {post.board_category === "notice" && (
                <p className={noticeDetailBadgeClass}>{t("board.badge.notice")}</p>
              )}
              {post.board_category === "patch" && (
                <p className={patchDetailBadgeClass}>{t("board.tab.patch")}</p>
              )}
              {post.board_category === "free" && (
                <p className={freeDetailBadgeClass}>{t("board.tab.free")}</p>
              )}
              <h1 className="break-words text-2xl font-bold text-chess-primary [overflow-wrap:anywhere] sm:text-3xl">
                {post.title}
              </h1>
              <div className="mt-3 flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1 text-lg text-chess-muted sm:text-[1.08rem]">
                <AuthorNameLink
                  author={post.author}
                  avatarSize={32}
                  className="min-w-0 font-semibold text-chess-primary hover:text-chess-accent hover:underline underline-offset-2 sm:text-lg"
                />
                <span className="shrink-0 tabular-nums opacity-90">
                  · {formatPostDateTime(post.created_at, language)}
                </span>
              </div>
              <p className="mt-4 whitespace-pre-wrap break-words text-xl leading-relaxed text-chess-primary [overflow-wrap:anywhere] sm:text-[1.2rem]">
                {post.body}
              </p>
              {postActions}
            </article>
          )}

          {editing && chessImported && !post.board_category && (
            <ForumBoardEditOverlay
              open={boardOverlayOpen}
              onClose={() => setBoardOverlayOpen(false)}
              boardFen={editFen}
              recordStartFen={editRecordStartFen}
              onBoardFenChange={onOverlayBoardFen}
              onDeleteBoard={removeBoard}
              busy={busy}
              inputClassName={inputClass}
              ariaTitleId="forum-board-overlay-title-edit"
              annotations={editBoardAnnotations}
              onAnnotationsChange={setEditBoardAnnotations}
              recordMoves={editRecordMoves}
              onRecordMovesChange={setEditRecordMoves}
              moveUcis={editMoveUcis}
              onMoveUcisChange={setEditMoveUcis}
              onRecordStartFenChange={setEditRecordStartFen}
              recordingStartHint={post.pgn_text?.trim() ? editRecordStartFen : null}
              preserveMovesWhenEnteringRecord={Boolean(post.pgn_text?.trim())}
            />
          )}

          <section id={isBoardPath ? undefined : "forum-comments"} tabIndex={isBoardPath ? undefined : -1} className={isBoardPath ? "pixel-frame p-4" : `${styles.discussion} scroll-mt-20`}>
            <h2 className="text-lg font-semibold">
              {t("forum.commentsWithCount").replace("{n}", String(post.comment_count))}
            </h2>
            <form onSubmit={onAddComment} className="mt-3 space-y-2">
              {sessionLoading && (
                <p className="text-xs text-chess-muted">{t("forum.checkingAccount")}</p>
              )}
              {replyingTo && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-chess-border/70 bg-chess-surface/50 px-3 py-2 text-sm text-chess-primary dark:bg-chess-elevated/30">
                  <span className="min-w-0 [overflow-wrap:anywhere]">
                    {t("forum.replyingTo").replace("{name}", replyingTo.author.display_name)}
                  </span>
                  <button
                    type="button"
                    onClick={() => setReplyingTo(null)}
                    className="font-pixel shrink-0 pixel-btn px-2 py-1 text-xs text-chess-muted hover:text-chess-primary"
                  >
                    {t("forum.cancelReply")}
                  </button>
                </div>
              )}
              <textarea
                ref={commentRef}
                aria-label={isBoardPath ? undefined : t("forum.commentPlaceholder")}
                value={commentBody}
                onChange={(e) => setCommentBody(e.target.value)}
                required
                rows={3}
                placeholder={t("forum.commentPlaceholder")}
                disabled={sessionLoading}
                className="w-full pixel-input px-3 py-2 text-lg leading-relaxed break-words [overflow-wrap:anywhere] disabled:opacity-60 sm:text-[1.05rem]"
              />
              <button
                type="submit"
                disabled={busy || sessionLoading}
                className={isBoardPath ? "font-pixel pixel-btn bg-chess-accent px-4 py-2 text-sm font-semibold text-white border-chess-accent disabled:opacity-50" : styles.button}
              >
                {t("forum.commentPost")}
              </button>
            </form>
            <div className="mt-4 space-y-3">
              {pagedComments.map((c) => (
                <article
                  key={c.id}
                  className={`${isBoardPath ? "pixel-frame p-3" : styles.comment} ${
                    c.parent_comment_id
                      ? "ml-3 border-l-2 border-chess-border/60 pl-3 sm:ml-4"
                      : ""
                  }`}
                >
                  {editingCommentId === c.id ? (
                    <form onSubmit={onSaveComment} className="space-y-2">
                      <textarea
                        aria-label={isBoardPath ? undefined : t("forum.commentPlaceholder")}
                        value={editCommentBody}
                        onChange={(e) => setEditCommentBody(e.target.value)}
                        required
                        minLength={1}
                        maxLength={10000}
                        rows={3}
                        className="w-full pixel-input px-3 py-2 text-lg leading-relaxed break-words [overflow-wrap:anywhere] sm:text-[1.05rem]"
                      />
                      <div className="flex gap-2">
                        <button
                          type="submit"
                          disabled={busy}
                          className="font-pixel pixel-btn bg-chess-accent px-3 py-1 text-xs font-semibold text-white border-chess-accent disabled:opacity-50"
                        >
                          {t("forum.save")}
                        </button>
                        <button
                          type="button"
                          onClick={cancelEditComment}
                          className="font-pixel pixel-btn px-3 py-1 text-xs"
                        >
                          {t("settings.cancel")}
                        </button>
                      </div>
                    </form>
                  ) : (
                    <p className="whitespace-pre-wrap break-words text-lg leading-relaxed text-chess-primary [overflow-wrap:anywhere] sm:text-[1.1rem]">
                      {c.body}
                    </p>
                  )}
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <div className={isBoardPath ? "flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-lg text-chess-muted sm:text-[1.08rem]" : styles.byline}>
                      <AuthorNameLink
                        author={c.author}
                        avatarSize={isBoardPath ? 26 : 22}
                        className={isBoardPath ? "min-w-0 font-semibold text-chess-primary hover:text-chess-accent hover:underline underline-offset-2 sm:text-lg" : "font-semibold"}
                      />
                      <span className="shrink-0 tabular-nums opacity-90">
                        · {formatPostDateTime(c.created_at, language)}
                      </span>
                    </div>
                    {editingCommentId !== c.id && status === "authenticated" && (
                      <div className="flex flex-wrap items-center gap-2">
                        {!c.parent_comment_id && (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingCommentId(null);
                              setReplyingTo((prev) => (prev?.id === c.id ? null : c));
                              if (!isBoardPath) commentRef.current?.focus();
                            }}
                            className="text-xs text-chess-muted hover:text-chess-accent hover:underline"
                          >
                            {t("forum.reply")}
                          </button>
                        )}
                        {c.can_edit && (
                          <>
                            <button
                              type="button"
                              onClick={() => beginEditComment(c)}
                              className="text-xs text-chess-accent hover:underline"
                            >
                              {t("forum.edit")}
                            </button>
                            <button
                              type="button"
                              onClick={() => onDeleteComment(c.id)}
                              className="text-xs text-red-500 hover:underline"
                            >
                              {t("forum.delete")}
                            </button>
                          </>
                        )}
                        {myUserId && c.author.id !== myUserId && !isForumAdminAuthor(c.author.role) && (
                          <button
                            type="button"
                            onClick={() => openReportComment(c.id)}
                            className="text-xs text-chess-muted hover:underline"
                          >
                            {t("forum.reportShort")}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </article>
              ))}
            </div>
            {commentsPageCount > 1 && (
              <div className="mt-3 flex items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={() => setCommentPage(commentPage - 1)}
                  disabled={commentPage === 1}
                  className="font-pixel pixel-btn px-3 py-1.5 text-xs disabled:opacity-50"
                >
                  {t("forum.pagination.prev")}
                </button>
                <span className="font-pixel text-xs text-chess-muted tabular-nums">
                  {commentPage} / {commentsPageCount}
                </span>
                <button
                  type="button"
                  onClick={() => setCommentPage(commentPage + 1)}
                  disabled={commentPage === commentsPageCount}
                  className="font-pixel pixel-btn px-3 py-1.5 text-xs disabled:opacity-50"
                >
                  {t("forum.pagination.next")}
                </button>
              </div>
            )}
          </section>

          <ReportModal
            open={reportOpen && reportTarget !== null}
            title={reportTarget === "post" ? t("forum.reportPostTitle") : t("forum.reportCommentTitle")}
            busy={reportBusy}
            onClose={() => {
              setReportOpen(false);
              setReportTarget(null);
            }}
            onSubmit={onReportSubmit}
          />
        </>
      )}
    </section>
  );
}
