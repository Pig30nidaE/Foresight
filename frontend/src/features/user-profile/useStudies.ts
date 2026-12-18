import { useMemo } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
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
  const saved = useQuery({
    queryKey: ["community", "saved", userId],
    queryFn: async () => getSavedArticles(await profileToken()),
  });
  const privateStudies = useInfiniteQuery({
    queryKey: ["private-studies", userId, query],
    staleTime: 0,
    initialPageParam: 1,
    queryFn: async ({ pageParam }) => getMyStudies(await profileToken(), pageParam, size, query),
    getNextPageParam: nextPage<Study>,
  });
  const publicPosts = useInfiniteQuery({
    queryKey: ["published-studies", userId, query],
    staleTime: 0,
    initialPageParam: 1,
    queryFn: async ({ pageParam }) => getMyPosts(await profileToken(), pageParam, size, { forumOnly: true, q: query }),
    getNextPageParam: nextPage<ProfilePostItem>,
  });
  const { entries, counts } = useMemo(() => {
    const entries: Entry[] = [];
    const counts: Record<Shelf, number> = {
      all: 0, draft: 0, bookmark: 0,
      private: privateStudies.data?.pages[0].total ?? 0,
      public: publicPosts.data?.pages[0].total ?? 0,
    };
    const q = query.toLowerCase();
    for (const article of saved.data ?? []) {
      if (q && !article.title.toLowerCase().includes(q) && !article.paper?.opening.toLowerCase().includes(q)) continue;
      counts[article.kind]++;
      if (shelf === "all" || shelf === article.kind) entries.push({ kind: article.kind, data: article });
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
    entries.sort((a, b) => timestamp(b) - timestamp(a));
    return { entries, counts };
  }, [saved.data, privateStudies.data, publicPosts.data, shelf, query]);

  // Both ordered sources must cover the next slice before merging it with the saved articles.
  async function loadMore() {
    const next = limit + size;
    const results = await Promise.all([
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
    fetching: privateStudies.isFetchingNextPage || publicPosts.isFetchingNextPage,
    error: saved.error ?? privateStudies.error ?? publicPosts.error,
    retry: saved.isError ? saved.refetch : privateStudies.isError ? privateStudies.refetch : publicPosts.refetch,
  };
}
