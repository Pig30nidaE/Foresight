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
  const { entries, counts } = useMemo(() => {
    const entries: Entry[] = [];
    const counts: Record<Shelf, number> = {
      all: 0,
      draft: saved.data?.pages[0].drafts ?? 0,
      bookmark: saved.data?.pages[0].bookmarks ?? 0,
      private: privateStudies.data?.pages[0].total ?? 0,
      public: publicPosts.data?.pages[0].total ?? 0,
    };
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
    counts.all = counts.private + counts.public + counts.draft + counts.bookmark;
    // Public posts are paged by publication date; saved work is paged by last edit.
    function timestamp(entry: Entry) {
      return Date.parse(entry.kind === "public" ? entry.data.created_at : entry.data.updated_at);
    }
    if (shelf === "all") entries.sort((a, b) => timestamp(b) - timestamp(a));
    return { entries, counts };
  }, [saved.data, privateStudies.data, publicPosts.data, shelf, kind]);

  // Each ordered source must cover the next slice before merging.
  async function loadMore() {
    const next = limit + size;
    const results = await Promise.all([
      (shelf === "all" || kind) && saved.data && saved.hasNextPage && saved.data.pages.length * size < next
        ? saved.fetchNextPage() : undefined,
      (shelf === "all" || shelf === "private") && privateStudies.data && privateStudies.hasNextPage && privateStudies.data.pages.length * size < next
        ? privateStudies.fetchNextPage() : undefined,
      (shelf === "all" || shelf === "public") && publicPosts.data && publicPosts.hasNextPage && publicPosts.data.pages.length * size < next
        ? publicPosts.fetchNextPage() : undefined,
    ]);
    return results.some((result) => result?.isError) ? limit : next;
  }
  return {
    entries: entries.slice(0, limit), counts, loadMore,
    pending: saved.isPending || privateStudies.isPending || publicPosts.isPending,
    fetching: saved.isFetchingNextPage || privateStudies.isFetchingNextPage || publicPosts.isFetchingNextPage,
    error: saved.error ?? privateStudies.error ?? publicPosts.error,
    retry: saved.isError ? saved.refetch : privateStudies.isError ? privateStudies.refetch : publicPosts.refetch,
  };
}
