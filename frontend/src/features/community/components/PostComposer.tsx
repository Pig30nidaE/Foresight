"use client";

import { Activity, memo, useCallback, useMemo, useRef, useState } from "react";
import { isAxiosError } from "axios";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Eye, Folder, Send } from "lucide-react";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { apiErrorDetail, isNetworkFailure } from "@/shared/lib/apiErrorDetail";
import { storeTransfer, transferStorageError } from "@/shared/lib/accountStorage";
import { backendSessionSignal } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import { createBoardPost, createForumPost, saveArticleDraft, shareArticleDraft, updateForumPost, type ArticleDraft, type BoardKind, type DraftRevision, type Paper } from "../api";
import { articleKinds, FORUM_BODY_LIMIT, FORUM_TITLE_LIMIT, label, PAPER_LIMITS, paperLimitError, topics } from "../lib/forumPaper";
import { emptyPaper, moveLabel, positionLine, type Attachment, type Manuscript } from "../lib/manuscript";
import { variationLine, type PgnReplayPosition } from "../lib/forumChess";
import { paragraph, readBlocks, writeBlocks } from "../lib/paperBlocks";
import { useCommunityAccount } from "../lib/useCommunityAccount";
import { refreshPublishedPosts, refreshSavedArticles } from "../lib/refreshPublishedPosts";
import ArticleSpread from "./ArticleSpread";
import AttachmentEditor from "./AttachmentEditor";
import BoardComposer from "./BoardComposer";
import CommunityDialog from "./CommunityDialog";
import ForumPaperEditor from "./ForumPaperEditor";
import ForumPositionFigure from "./ForumPositionFigure";
import type { ReplayControl } from "./ForumPgnReplay";
import styles from "./forum-paper.module.css";

type Props = {
  board: boolean;
  initial: Manuscript;
  initialRevision?: DraftRevision;
  onClose?: () => void;
};

type Dialog = "save" | "publish" | "share";

const BranchOptions = memo(function BranchOptions({ positions, ko }: { positions: PgnReplayPosition[]; ko: boolean }) {
  return positions.map((_, i) => <option key={i} value={i}>{i ? moveLabel(positions, i, true) : ko ? "처음" : "Start"}</option>);
});

export default function PostComposer({ board, initial, initialRevision, onClose }: Props) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const router = useRouter();
  const params = useSearchParams();
  const client = useQueryClient();
  const account = useCommunityAccount();
  const editing = "id" in initial;
  // A refetch while typing must not advance the revision our local edits started from.
  const [postUpdatedAt] = useState(editing ? initial.updated_at : null);
  const [title, setTitle] = useState(initial.title);
  const [blocks, setBlocks] = useState(() => board ? [paragraph(initial.body)] : readBlocks(initial.body));
  const body = useMemo(() => writeBlocks(blocks), [blocks]);
  const [paper, setPaper] = useState(initial.paper ?? { ...emptyPaper, topic: null, ply: null });
  // Move notes and the published starting position belong to the main line.
  const [alternativeStep, setAlternativeStep] = useState<number | null>(null);
  const [chosenKind, setKind] = useState<BoardKind>();
  const category = params.get("category");
  const official = account.me?.role === "admin" && (category === "notice" || category === "patch") ? category : undefined;
  const kind = chosenKind ?? (editing ? initial.board_category : official) ?? (category === "free" ? "free" : "question");
  const [thumbnail, setThumbnail] = useState(initial.thumbnail_image_url ?? null);
  const [attachment, setAttachment] = useState<Attachment>(() => ({ fen_initial: initial.fen_initial, pgn_text: initial.pgn_text, board_annotations: initial.board_annotations ?? null }));
  const [boardOpen, setBoardOpen] = useState(false);
  const [uploads, setUploads] = useState(0);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [preview, setPreview] = useState(false);
  const lastField = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);
  const [dialog, setDialog] = useState<Dialog | undefined>(initialRevision && params.get("share") === "1" ? "share" : undefined);
  const [revision, setRevision] = useState(initialRevision);
  const shareToken = revision?.share_token;
  const submission = useMutation({
    mutationFn: write,
    onError: (err) => {
      const status = isAxiosError(err) ? err.response?.status : undefined;
      if ((editing || revision) && (status === 404 || status === 409)) {
        if (revision) {
          setRevision(current => current && { ...current, share_token: null });
          void refreshSavedArticles(client);
        }
        setError(status === 404
          ? ko ? "원본을 찾을 수 없습니다. 나가기 전에 작성한 내용을 복사해 주세요."
            : "Original not found. Copy your edits before leaving."
          : ko ? "원고가 다른 곳에서 변경됐습니다. 작성한 내용을 복사한 뒤 최신 원고를 열어 주세요."
            : "This draft changed elsewhere. Copy your edits before opening the latest version.");
      } else if (isNetworkFailure(err)) {
        setError(ko ? "연결이 끊겼습니다. 다시 보내기 전에 처리 결과를 확인해 주세요."
          : "Connection lost. Check whether the change went through before trying again.");
      } else setError(apiErrorDetail(err));
    },
  });
  const busy = submission.isPending || (submission.isSuccess && submission.variables === "publish");
  const disabled = busy || uploads > 0 || account.status === "loading";
  const hasBoard = Boolean(attachment.fen_initial || attachment.pgn_text);
  const positions = useMemo(() => positionLine(attachment.fen_initial, attachment.pgn_text), [attachment]);
  const current = Math.min(paper.ply ?? 0, positions.length - 1);
  const draft: ArticleDraft = { ...attachment, title, body, paper, thumbnail_image_url: thumbnail };
  const cancel = onClose ?? (() => router.replace(board ? "/board" : "/forum"));
  const changePaper = useCallback((changes: Partial<Paper>) => {
    if ("variation" in changes || "variation_ply" in changes || "ply" in changes) setAlternativeStep(null);
    setPaper(prev => ({ ...prev, ...changes }));
  }, []);
  const replay = useMemo<ReplayControl>(() => ({
    step: alternativeStep ?? current,
    variation: alternativeStep !== null,
    select: (step, variation) => variation ? setAlternativeStep(step) : changePaper({ ply: step }),
  }), [alternativeStep, current, changePaper]);
  const openDialog = (next: Dialog) => { setError(""); setMessage(""); setDialog(next); };
  const closeDialog = () => { if (!busy) { setError(""); setDialog(undefined); } };
  const shareUrl = shareToken && typeof window !== "undefined" ? `${window.location.origin}/forum?shared=${encodeURIComponent(shareToken)}` : "";

  function storeAttachment(next: Attachment) {
    if (next.pgn_text !== attachment.pgn_text || next.fen_initial !== attachment.fen_initial) {
      const line = positionLine(next.fen_initial, next.pgn_text);
      const notes: Record<string, string> = {};
      for (const [key, text] of Object.entries(paper.notes)) {
        if (line[Number(key)] && line[Number(key)].fen === positions[Number(key)]?.fen) notes[key] = text;
      }
      const extended = line.length > positions.length && positions.every((pos, i) => pos.fen === line[i].fen);
      changePaper({ notes, ply: line.length - 1, ...(!extended && { variation: "", variation_ply: 0 }) });
    }
    setAttachment(next);
    setBoardOpen(false);
  }

  function submit(action: Dialog | "revoke") {
    if (disabled) return;
    setError("");
    setMessage("");
    // Only the still-open editor may redirect after the server commits.
    submission.mutate(action, { onSuccess: (href) => {
      if (href) router.replace(href);
      else if (action === "publish") cancel();
    } });
  }

  async function write(action: Dialog | "revoke") {
    if (action === "revoke" && revision) {
      setRevision(await shareArticleDraft(await account.requireToken(), revision, false));
      void refreshSavedArticles(client);
      setMessage(ko ? "링크 공유를 중지했습니다." : "Link disabled.");
      return;
    }
    if (!title.trim() || (action === "publish" && !body.trim())) throw new Error(t("forum.error.titleBodyRequired"));
    if (title.length > FORUM_TITLE_LIMIT) throw new Error(t("forum.error.titleTooLong"));
    if (body.length > FORUM_BODY_LIMIT) throw new Error(ko ? "본문은 50,000자까지 입력할 수 있습니다." : "The body can contain up to 50,000 characters.");
    const limitError = paperLimitError(paper, ko, ply =>
      ply && positions[ply] ? moveLabel(positions, ply, true) : ko ? "시작 국면" : "Starting position");
    if (limitError) throw new Error(limitError);
    if (!variationLine(positions[paper.variation_ply]?.fen, paper.variation)) throw new Error(ko ? "대안 수순을 확인하세요." : "Check the alternative line.");
    const payload = { ...draft, title: title.trim() };
    if (action === "save" || action === "share") {
      const session = backendSessionSignal();
      const token = await account.requireToken();
      const saved = await saveArticleDraft(token, payload, revision);
      setRevision(saved);
      try {
        if (action === "share") {
          session.throwIfAborted();
          setRevision(await shareArticleDraft(token, saved, true));
          setMessage(ko ? "링크가 만들어졌습니다." : "Link created.");
        } else {
          setDialog(undefined);
          setMessage(ko ? "내 연구에 저장했습니다." : "Saved to My studies.");
        }
      } finally {
        void refreshSavedArticles(client);
      }
      return;
    }
    if (editing && postUpdatedAt !== null) {
      await updateForumPost(initial.id, await account.requireToken(), {
        ...payload, post_updated_at: postUpdatedAt, ...(board && (kind === "free" || kind === "question") && { kind }),
      });
      await client.invalidateQueries({ queryKey: ["community", "post"] });
      refreshPublishedPosts(client, board);
      return;
    }
    // A signed-in manuscript must never be silently published as a guest.
    const token = account.authenticated || revision ? await account.requireToken() : null;
    const created = board ? await createBoardPost(token, { ...payload, kind }) : await createForumPost(token, {
      ...payload, draft_id: revision?.id, draft_updated_at: revision?.updated_at,
    });
    refreshPublishedPosts(client, board);
    return forumPostHref({ ...created, board_category: board ? kind : null });
  }

  const overlay = boardOpen && <AttachmentEditor initial={attachment} onClose={() => setBoardOpen(false)} onSave={storeAttachment} />;
  if (board) return <>
    <BoardComposer draft={draft} paper={paper} positions={positions} kind={kind} setKind={setKind} setTitle={setTitle} setBody={text => setBlocks([paragraph(text)])}
      changePaper={changePaper} admin={account.me?.role === "admin"} editing={editing} busy={disabled} error={error} onOpen={() => setBoardOpen(true)}
      onAttachment={storeAttachment} onCancel={cancel} onSubmit={() => void submit("publish")} />
    {overlay}
  </>;
  const author = editing ? initial.author.display_name : account.me?.display_name || (account.authenticated ? "" : ko ? "익명" : "Guest");
  const publish = editing ? (ko ? "수정 완료" : "Update") : (ko ? "발행" : "Publish");
  function continueEditing() {
    setPreview(false);
    requestAnimationFrame(() => lastField.current?.focus());
  }

  function signIn() {
    try {
      const id = storeTransfer("login", null, draft);
      router.push(`/auth/signin?callbackUrl=${encodeURIComponent(`/forum?compose=1&resume=${id}`)}`);
    } catch (err) {
      setError(transferStorageError(err, ko));
    }
  }
  return <>
    <header className={styles.bar}>
      {preview ? <>
        <button type="button" className={styles.button} onClick={continueEditing} disabled={busy}><ArrowLeft size={16} />{ko ? "편집 계속" : "Continue editing"}</button>
        <strong className="text-lg">{ko ? "미리보기" : "Preview"}</strong>
      </> : <div className={styles.barGroup}>
        <button type="button" className={styles.button} disabled={disabled} onClick={cancel}><ArrowLeft size={16} />{editing ? t("settings.cancel") : (ko ? "목록" : "List")}</button><i aria-hidden />
        <div className={styles.segments}>{articleKinds.map(kind => <button type="button" key={kind} aria-pressed={paper.kind === kind} onClick={() => changePaper({ kind })}>{label(kind, ko)}</button>)}</div>
        <select aria-label={ko ? "주제 선택" : "Topic"} value={paper.topic ?? ""} onChange={e => changePaper({ topic: topics.find(k => k === e.target.value) ?? null })}>
          <option value="">{ko ? "주제" : "Topic"}</option>{topics.map(k => <option key={k} value={k}>{label(k, ko)}</option>)}
        </select>
      </div>}
      <div className={styles.barGroup}>
        {!preview && <>
          <Link href="/mypage?tab=studies" className={styles.button}><Folder size={15} />{ko ? "내 연구" : "My studies"}</Link><i aria-hidden />
          <button type="button" className={styles.button} disabled={disabled} onClick={() => setPreview(true)}><Eye size={16} />{ko ? "미리보기" : "Preview"}</button>
          <button type="button" className={styles.button} disabled={disabled} onClick={() => openDialog("save")}><Check size={16} />{t("forum.save")}</button>
        </>}
        <button type="button" className={styles.primary} onClick={() => openDialog("publish")} disabled={disabled}><Send size={16} />{publish}</button>
      </div>
    </header>
    {!dialog && (error ? <p className={styles.error} role="alert">{error}</p> : message && <p className={styles.status} role="status">{message}</p>)}
    {preview && <ArticleSpread article={draft} author={author} />}
    <Activity mode={preview ? "hidden" : "visible"}>
    <div className={styles.spread} onFocusCapture={({ target }) => {
      if ((target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement)
          && target.type !== "file" && !target.closest("dialog")) lastField.current = target;
    }}>
      <ForumPaperEditor title={title} setTitle={setTitle} blocks={blocks} setBlocks={setBlocks} paper={paper} changePaper={changePaper}
        move={hasBoard && alternativeStep === null ? moveLabel(positions, current, true) || (ko ? "국면" : "Position") : ""}
        canUpload={account.authenticated} onUploadChange={active => setUploads(n => n + (active ? 1 : -1))} setError={setError}
        onBoardOpen={() => setBoardOpen(true)} thumbnail={thumbnail} setThumbnail={setThumbnail} />
      <aside className="min-w-0">
        {hasBoard ? <>
          <ForumPositionFigure fen={attachment.fen_initial} pgn={attachment.pgn_text} annotations={attachment.board_annotations}
            positions={positions} paper={paper} control={replay} />
          <div className={styles.metadata}>
            <label>{ko ? "대안" : "Alternative"} <select aria-label={ko ? "시작 수" : "Branch from"} value={paper.variation_ply} onChange={e => changePaper({ variation_ply: Number(e.target.value) })}>
              <BranchOptions positions={positions} ko={ko} />
            </select></label>
            <input aria-label={ko ? "대안 수순" : "Alternative moves"} placeholder={ko ? "대안 수순 (SAN)" : "Alternative line (SAN)"} value={paper.variation} maxLength={PAPER_LIMITS.variation} onChange={e => changePaper({ variation: e.target.value })} />
          </div>
        </> : <div className={styles.figure}>
          <button type="button" className="w-full text-left font-medium text-chess-analysis" onClick={() => setBoardOpen(true)}>
            <span className="flex min-h-11 items-center">{ko ? "초기 국면에서 시작" : "Start from the initial position"}</span>
            <PositionThumbnail fen={positions[0].fen} className={styles.diagram} />
          </button>
        </div>}
      </aside>
    </div>
    </Activity>
    {overlay}
    {dialog && <CommunityDialog title={dialog === "save" ? (ko ? "내 연구에 저장" : "Save to My studies") : (ko ? "공유·발행" : "Share and publish")} onClose={closeDialog}>
      {dialog !== "save" && !editing && <div className={styles.segments}>
        <button type="button" disabled={busy} aria-pressed={dialog === "share"} onClick={() => openDialog("share")}>{ko ? "링크 공유" : "Share link"}</button>
        <button type="button" disabled={busy} aria-pressed={dialog === "publish"} onClick={() => openDialog("publish")}>{ko ? "포럼 발행" : "Publish"}</button>
      </div>}
      <label>{t("forum.titleLabel")}<input disabled={busy} maxLength={FORUM_TITLE_LIMIT} value={title} onChange={e => setTitle(e.target.value)} /></label>
      {dialog === "save" ? <p>{ko ? "비공개 원고" : "Private manuscript"}</p> : dialog === "publish" ? <p>{attachment.pgn_text
        ? ko ? "원본 PGN의 주석과 분기도 공개됩니다." : "The original PGN, including its notes and variations, will be public."
        : ko ? "글과 주석이 모두에게 공개됩니다." : "The article and its annotations will be public."}</p> : <>
        <p>{ko ? "링크가 있는 사람만 읽을 수 있습니다." : "Only people with the link can read this draft."}</p>
        {shareUrl && <><input readOnly aria-label="URL" value={shareUrl} onFocus={e => e.target.select()} />
          <button type="button" className={styles.button} disabled={busy} onClick={() => void submit("revoke")}>{ko ? "링크 해제" : "Revoke link"}</button>
          <button type="button" className={styles.button} disabled={busy} onClick={async () => {
            try { await navigator.clipboard.writeText(shareUrl); setMessage(ko ? "복사했습니다." : "Copied."); }
            catch (err) { setError(apiErrorDetail(err)); }
          }}>{ko ? "링크 복사" : "Copy link"}</button></>}
      </>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      <footer>
        <button type="button" className={styles.button} onClick={closeDialog} disabled={busy}>{t("settings.cancel")}</button>
        {dialog !== "publish" && !account.authenticated ? <button type="button" className={styles.primary} onClick={signIn}>{ko ? "로그인" : "Sign in"}</button> : <button type="button" className={styles.primary} disabled={disabled} onClick={() => void submit(dialog)}>
          {dialog === "save" ? t("forum.save") : dialog === "share" ? (ko ? "링크 만들기" : "Create link") : editing ? publish : (ko ? "포럼 발행" : "Publish")}
        </button>}
      </footer>
    </CommunityDialog>}
  </>;
}
