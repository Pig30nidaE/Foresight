"use client";

import { useMemo, useRef, useState, type FormEvent } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Loader2, PenLine, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";

import { createForumPost, getForumPosts } from "@/features/community/api";
import ForumBoardEditOverlay from "@/features/community/components/ForumBoardEditOverlay";
import ForumIndexEntry from "@/features/community/components/ForumIndexEntry";
import ForumPaperEditor from "@/features/community/components/ForumPaperEditor";
import ForumPositionFigure from "@/features/community/components/ForumPositionFigure";
import ForumRecordedMoveChips from "@/features/community/components/ForumRecordedMoveChips";
import {
  buildPgnFromStartAndUcis,
  DEFAULT_START_FEN,
  fenAfterUcis,
  sanListFromStartAndUcis,
} from "@/features/community/lib/forumChess";
import {
  boardAnnotationsToPayload,
  emptyBoardAnnotations,
  pruneAnnotationsBeyondPly,
} from "@/features/community/lib/forumBoardAnnotations";
import { FORUM_TITLE_LIMIT } from "@/features/community/lib/forumPaper";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "@/features/community/components/forum-paper.module.css";

const PAGE_SIZE = 8;

type Continuation = { cursor: string } | { page: number };

export default function ForumPage() {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const { status } = useSession();
  const [creating, setCreating] = useState(false);
  const [sort, setSort] = useState("new");
  const [searchDraft, setSearchDraft] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const writeButton = useRef<HTMLButtonElement>(null);
  const feed = useInfiniteQuery({
    queryKey: ["forum", "posts", sort, searchQuery],
    initialPageParam: null as Continuation | null,
    queryFn: ({ pageParam }) => getForumPosts({ sort, limit: PAGE_SIZE, ...(searchQuery ? { q: searchQuery } : {}), ...pageParam }),
    getNextPageParam: ({ next_cursor, next_page }): Continuation | undefined =>
      next_cursor ? { cursor: next_cursor } : next_page ? { page: next_page } : undefined,
    staleTime: 0,
    refetchOnWindowFocus: false,
  });
  const posts = useMemo(() => {
    if (!feed.data) return [];
    const { pages } = feed.data;
    if (pages.length === 1) return pages[0].items;
    const seen = new Set<string>();
    return pages.flatMap(page => page.items.filter(({ id }) => {
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    }));
  }, [feed.data]);
  const { isPending: loading, isFetchingNextPage: loadingMore, isError: postsError } = feed;

  if (creating) {
    return <ForumCompose onCancel={() => {
      setCreating(false);
      requestAnimationFrame(() => writeButton.current?.focus());
    }} />;
  }

  return (
    <section className={styles.index}>
      <header className={styles.masthead}>
        <div>
          <p className={styles.kicker}>{t("community.section")}</p>
          <h1>{t("nav.forum")}</h1>
        </div>
        <button ref={writeButton} type="button" className={styles.primary} onClick={() => setCreating(true)} disabled={status === "loading"}>
          <PenLine size={16} aria-hidden />{t("forum.newPost")}
        </button>
      </header>
      <div className={styles.tools}>
        <form role="search" className={styles.search} onSubmit={(e) => { e.preventDefault(); setSearchQuery(searchDraft.trim()); }}>
          <input
            type="search"
            value={searchDraft}
            onChange={(e) => { setSearchDraft(e.target.value); if (!e.target.value) setSearchQuery(""); }}
            placeholder={t("forum.search.placeholder")}
            aria-label={t("forum.search.placeholder")}
            enterKeyHint="search"
            maxLength={100}
          />
          <button type="submit" className={styles.iconButton} aria-label={t("board.search.submit")}><Search size={18} aria-hidden /></button>
        </form>
        <select value={sort} aria-label={t("board.sort.label")} onChange={(e) => setSort(e.target.value)}>
          <option value="new">{t("board.sort.new")}</option>
          <option value="old">{t("board.sort.old")}</option>
          <option value="likes">{t("board.sort.likes")}</option>
          <option value="comments">{t("board.sort.comments")}</option>
        </select>
      </div>
      {loading && <p className={styles.status} role="status"><Loader2 size={16} className="motion-safe:animate-spin" aria-hidden />{t("forum.listLoading")}</p>}
      {!loading && !postsError && posts.length === 0 && (
        <p className={styles.status} role="status">{searchQuery ? (ko ? "검색 결과가 없습니다." : "No matching posts.") : t("forum.empty.none")}</p>
      )}
      <div aria-busy={loading || loadingMore}>
        {posts.map((post) => <ForumIndexEntry key={post.id} post={post} />)}
      </div>
      {postsError && (
        <div className={styles.status}>
          <p role="alert" className={styles.error}>{t("forum.error.loadList")}</p>
          <button type="button" className={styles.button} disabled={feed.isFetching} onClick={() => void (feed.isFetchNextPageError ? feed.fetchNextPage() : feed.refetch())}>{ko ? "다시 시도" : "Retry"}</button>
        </div>
      )}
      {!postsError && feed.hasNextPage && (
        <button type="button" onClick={() => void feed.fetchNextPage()} disabled={feed.isFetching} className={`${styles.button} my-4`}>
          {t(loadingMore ? "forum.loadMoreBusy" : "forum.loadMore")}
        </button>
      )}
    </section>
  );
}

function ForumCompose({ onCancel }: { onCancel: () => void }) {
  const { t } = useTranslation();
  const { status } = useSession();
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [thumbnail, setThumbnail] = useState<string | null>(null);
  const [boardAttached, setBoardAttached] = useState(false);
  const [boardOpen, setBoardOpen] = useState(false);
  const [boardFen, setBoardFen] = useState(DEFAULT_START_FEN);
  const [recordStart, setRecordStart] = useState(DEFAULT_START_FEN);
  const [record, setRecord] = useState(false);
  const [moves, setMoves] = useState<string[]>([]);
  const [annotations, setAnnotations] = useState(emptyBoardAnnotations);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sanList = useMemo(() => sanListFromStartAndUcis(recordStart, moves), [recordStart, moves]);
  const pgn = useMemo(() => moves.length ? buildPgnFromStartAndUcis(recordStart, moves) : null, [recordStart, moves]);
  const attachmentFen = pgn || record ? recordStart : boardFen;
  const displayFen = useMemo(() => record ? fenAfterUcis(recordStart, moves) ?? recordStart : boardFen, [record, recordStart, moves, boardFen]);
  const attachmentAnnotations = useMemo(() => boardAnnotationsToPayload(annotations), [annotations]);

  const removeBoard = () => {
    setBoardAttached(false);
    setBoardOpen(false);
    setBoardFen(DEFAULT_START_FEN);
    setRecordStart(DEFAULT_START_FEN);
    setRecord(false);
    setMoves([]);
    setAnnotations(emptyBoardAnnotations());
  };

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy || status === "loading") return;
    if (!title.trim() || !body.trim()) { setError(t("forum.error.titleBodyRequired")); return; }
    if (title.trim().length > FORUM_TITLE_LIMIT) { setError(t("forum.error.titleTooLong")); return; }
    if (boardAttached && moves.length && !pgn) { setError(t("forum.error.pgnBuildFailed")); return; }
    setBusy(true);
    setError(null);
    try {
      // Guests can publish, but a signed-in draft must never silently become anonymous.
      const token = status === "authenticated" ? await getBackendJwt() : null;
      if (status === "authenticated" && !token) throw new Error(t("forum.error.backendJwt"));
      const { id, public_id } = await createForumPost(token, {
        title: title.trim(),
        body,
        pgn_text: pgn,
        fen_initial: boardAttached ? attachmentFen.trim() || null : null,
        board_annotations: boardAttached ? attachmentAnnotations : null,
        thumbnail_image_url: thumbnail,
      });
      router.push(`/forum/${public_id ?? id}`);
    } catch (e) {
      setError(apiErrorDetail(e));
      setBusy(false);
    }
  };

  return (
    <section className={styles.paper} aria-label={t("forum.compose.title")}>
      <h1 className={styles.crumb}>{t("forum.compose.title")}</h1>
      <ForumPaperEditor
        mode="create" title={title} body={body} onTitleChange={setTitle} onBodyChange={setBody}
        onCancel={onCancel} onSave={submit} busy={busy} error={error} setError={setError}
        canUpload={status === "authenticated"} boardAttached={boardAttached} boardFen={displayFen}
        onBoardOpen={() => { setBoardAttached(true); setBoardOpen(true); }} onBoardRemove={removeBoard}
        thumbnail={thumbnail} onThumbnailChange={setThumbnail}
        boardPreview={boardAttached && <ForumPositionFigure fen={attachmentFen} pgn={pgn} annotations={attachmentAnnotations} />}
        boardMoves={boardAttached && moves.length > 0 && (
          <ForumRecordedMoveChips sanList={sanList} active={record} onDeleteFromChipIndex={(keep) => {
            const remaining = moves.slice(0, keep);
            setMoves(remaining);
            setAnnotations((a) => pruneAnnotationsBeyondPly(a, keep === 0 ? -1 : keep));
            const next = fenAfterUcis(recordStart, remaining);
            if (next) setBoardFen(next);
          }} />
        )}
      />
      {boardAttached && (
        <ForumBoardEditOverlay
          open={boardOpen}
          onClose={() => setBoardOpen(false)}
          boardFen={boardFen}
          recordStartFen={recordStart}
          onBoardFenChange={setBoardFen}
          onDeleteBoard={removeBoard}
          busy={busy}
          inputClassName="w-full pixel-input px-4 py-3 text-sm text-chess-primary"
          annotations={annotations}
          onAnnotationsChange={setAnnotations}
          recordMoves={record}
          onRecordMovesChange={setRecord}
          moveUcis={moves}
          onMoveUcisChange={setMoves}
          onRecordStartFenChange={setRecordStart}
        />
      )}
    </section>
  );
}
