"use client";

import { useMemo, useState, type ReactNode } from "react";
import { useInfiniteQuery, type InfiniteData, type UseInfiniteQueryResult } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { getBoardPosts, getForumPosts, type ForumPostItem, type ForumPostListResponse } from "../api";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

type Continuation = { cursor: string } | { page: number };

export function useCommunityFeed(board: boolean, kind?: string, topic?: string) {
  const [sort, setSort] = useState("new");
  const [search, setSearch] = useState("");
  const feed = useInfiniteQuery({
    queryKey: ["community", board ? "board" : "forum", kind, topic, sort, search],
    initialPageParam: null as Continuation | null,
    queryFn: ({ pageParam, signal }) => (board ? getBoardPosts : getForumPosts)({
      sort, limit: board ? 14 : 10, ...(kind && { kind }), ...(topic && { topic }),
      ...(search && { q: search }), ...(!board && !pageParam && { counts: 1 }), ...pageParam,
    }, signal),
    getNextPageParam: ({ next_cursor, next_page }): Continuation | undefined =>
      next_cursor ? { cursor: next_cursor } : next_page ? { page: next_page } : undefined,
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
  return { board, posts, feed, search, setSearch, sort, setSort, counts: feed.data?.pages[0].counts };
}

type Listing = {
  board: boolean;
  posts: ForumPostItem[];
  feed: UseInfiniteQueryResult<InfiniteData<ForumPostListResponse>>;
  search: string;
  sort: string;
  setSearch: (value: string) => void;
  setSort: (value: string) => void;
};

export function FeedSearch({ listing }: { listing: Listing }) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const hint = listing.board ? (ko ? "제목, 작성자 검색" : "Search title or author") : (ko ? "제목, 저자, 오프닝" : "Title, author, opening");
  return (
    <form role="search" className={styles.search} onSubmit={(e) => {
      e.preventDefault();
      listing.setSearch(String(new FormData(e.currentTarget).get("q")).trim());
    }}>
      <input name="q" type="search" enterKeyHint="search" maxLength={100} defaultValue={listing.search}
        aria-label={hint} placeholder={hint} onChange={e => { if (!e.target.value) listing.setSearch(""); }} />
      <button type="submit" className={styles.iconButton} aria-label={t("board.search.submit")}><Search size={19} strokeWidth={2.5} aria-hidden /></button>
    </form>
  );
}

export function FeedSort({ listing }: { listing: Listing }) {
  const { t } = useTranslation();
  const Arrow = listing.sort === "old" ? ArrowUp : ArrowDown;
  return (
    <label className={styles.sort}>
      <select aria-label={t("board.sort.label")} value={listing.sort} onChange={e => listing.setSort(e.target.value)}>
        {(["new", "old", "likes", "comments"] as const).map(sort => <option value={sort} key={sort}>{t(`board.sort.${sort}`)}</option>)}
      </select>
      {!listing.board && <Arrow size={14} aria-hidden />}
    </label>
  );
}

export function PostFeed({ listing, children }: { listing: Listing; children: (post: ForumPostItem) => ReactNode }) {
  const { t, language } = useTranslation();
  const { posts, feed, board, search } = listing;
  return (
    <div aria-busy={feed.isFetching}>
      {posts.length > 0 && <div className={board ? undefined : styles.forumRows}>{posts.map(children)}</div>}
      {feed.isPending && <p role="status" className={styles.status}>{t(board ? "board.loading" : "forum.listLoading")}</p>}
      {!feed.isPending && !feed.isError && !posts.length && <p className={styles.status} role="status">
        {search ? (language === "ko" ? "검색 결과가 없습니다." : "No matching posts.") : t(board ? "board.empty" : "forum.empty.none")}
      </p>}
      {feed.isError ? <div className={styles.status}>
        <span role="alert" className={styles.error}>{t(board ? "board.error.list" : "forum.error.loadList")}</span>
        <button type="button" className={styles.button} onClick={() => void (feed.isFetchNextPageError ? feed.fetchNextPage() : feed.refetch())}>{language === "ko" ? "다시 시도" : "Retry"}</button>
      </div> : feed.hasNextPage && <button type="button" className={`${styles.button} mt-3`} disabled={feed.isFetching} onClick={() => void feed.fetchNextPage()}>
        {t(feed.isFetchingNextPage ? "forum.loadMoreBusy" : "forum.loadMore")}
      </button>}
    </div>
  );
}
