import { useMemo } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { getSavedArticles, type SavedArticle } from "@/features/community/api";
import { getMyStudies, type Study } from "@/features/lab/analysis/studies";
import { getMyPosts, type PaginatedProfileList } from "./api";
import { profileToken } from "./controls";
import type { ProfilePostItem } from "./types";

export type Shelf = "all" | "draft" | "private" | "public" | "bookmark";
export type Entry = { kind: "private"; data: Study } | { kind: "public"; data: ProfilePostItem } | { kind: "draft" | "bookmark"; data: SavedArticle };
const size = 4;

function nextPage<T>(last: PaginatedProfileList<T>, _pages: unknown[], page: number) {
  return page * size < last.total ? page + 1 : undefined;
}

export function useStudies(userId: string, query: string, shelf: Shelf, limit: number) {
  const kind = shelf === "draft" || shelf === "bookmark" ? shelf : undefined;
  const saved = useInfiniteQuery({
    queryKey: ["community", "saved", userId, query, kind],
    staleTime: 0,
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => getSavedArticles(await profileToken(), pageParam, size, kind, query, signal),
    getNextPageParam: nextPage<SavedArticle>,
  });
  const privateStudies = useInfiniteQuery({
    queryKey: ["private-studies", userId, query],
    staleTime: 0,
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => getMyStudies(await profileToken(), pageParam, size, query, signal),
    getNextPageParam: nextPage<Study>,
  });
  const publicPosts = useInfiniteQuery({
    queryKey: ["published-studies", userId, query],
    staleTime: 0,
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => getMyPosts(await profileToken(), pageParam, size, { forumOnly: true, q: query, signal }),
    getNextPageParam: nextPage<ProfilePostItem>,
  });
  const sources = shelf === "all" ? [saved, privateStudies, publicPosts]
    : [kind ? saved : shelf === "private" ? privateStudies : publicPosts];
  const missing = sources.filter(source => source.isError && !source.isFetchNextPageError);
  const drafts = saved.isRefetchError ? undefined : saved.data?.pages[0];
  const personal = privateStudies.isRefetchError ? undefined : privateStudies.data?.pages[0];
  const published = publicPosts.isRefetchError ? undefined : publicPosts.data?.pages[0];
  const counts: Record<Shelf, number | undefined> = {
    all: drafts && personal && published ? drafts.drafts + drafts.bookmarks + personal.total + published.total : undefined,
    draft: drafts?.drafts,
    bookmark: drafts?.bookmarks,
    private: personal?.total,
    public: published?.total,
  };

  const entries = useMemo(() => {
    const entries: Entry[] = [];
    if (shelf === "all" || kind) {
      for (const page of saved.data?.pages ?? []) {
        for (const data of page.items) entries.push({ kind: data.kind, data });
      }
    }
    if (shelf === "all" || shelf === "private") {
      for (const page of privateStudies.data?.pages ?? []) {
        for (const data of page.items) entries.push({ kind: "private", data });
      }
    }
    if (shelf === "all" || shelf === "public") {
      for (const page of publicPosts.data?.pages ?? []) {
        for (const data of page.items) entries.push({ kind: "public", data });
      }
    }
    // Public posts are paged by publication date; saved work is paged by last edit.
    function timestamp(entry: Entry) {
      return Date.parse(entry.kind === "public" ? entry.data.created_at : entry.data.updated_at);
    }
    if (shelf === "all") entries.sort((a, b) => timestamp(b) - timestamp(a));
    return entries;
  }, [saved.data, privateStudies.data, publicPosts.data, shelf, kind]);

  // The next item from an ordered source cannot precede its last loaded item.
  // Compare actual entries, not timestamps: different shelves can have ties.
  function needsPage(source: typeof sources[number]) {
    if (!source.hasNextPage) return false;
    const end = source.data?.pages.at(-1)?.items.at(-1);
    return entries.findIndex(entry => entry.data === end) < limit + size - 1;
  }

  async function loadMore() {
    const results = await Promise.all(sources.filter(needsPage).map(source => source.fetchNextPage()));
    return results.some(result => result.isError) ? limit : limit + size;
  }
  const nextError = sources.find(source => source.isFetchNextPageError && needsPage(source));
  return {
    entries: missing.length ? [] : entries.slice(0, limit), counts, loadMore,
    pending: sources.some(source => source.isPending),
    fetching: sources.some(source => source.isFetching),
    error: missing[0]?.error ?? nextError?.error,
    retry: missing.length ? () => { for (const source of missing) void source.refetch(); } : undefined,
  };
}
