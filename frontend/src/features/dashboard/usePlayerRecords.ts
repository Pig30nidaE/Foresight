"use client";

import { useEffect, useMemo } from "react";
import { infiniteQueryOptions, useInfiniteQuery, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { useBeforeDeadline } from "@/shared/hooks/useBeforeDeadline";
import { retryDeadline } from "@/shared/lib/apiErrorDetail";
import { getMyReviewIndex, type ReviewIndexItem } from "@/features/user-profile/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform } from "@/shared/types";
import { gameLookup, getPlayerProfile, getRecentGamesList } from "./api";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { gameRows, nextRecordCursor, recordBatch, recordPage, type RecordCursor, type RecordRow, type TimeFilter } from "./records";

const options = { staleTime: 300_000, gcTime: 1_800_000, refetchOnWindowFocus: false, retry: false };

type ProviderResult = { error: unknown; errorUpdatedAt: number };

export function useProviderCooldown(results: readonly (ProviderResult | undefined)[]) {
  const { language } = useTranslation();
  let until = 0;
  let receivedAt = 0;
  for (const result of results) {
    if (!result) continue;
    const deadline = retryDeadline(result.error, result.errorUpdatedAt);
    if (deadline > until) {
      until = deadline;
      receivedAt = result.errorUpdatedAt;
    }
  }
  const limited = useBeforeDeadline(until);
  if (!limited) return null;
  const deadline = new Date(until);
  const sameDay = deadline.toDateString() === new Date(receivedAt).toDateString();
  const time = deadline.toLocaleString(language === "en" ? "en-US" : "ko-KR", {
    dateStyle: sameDay ? undefined : "medium", timeStyle: "medium",
  });
  return language === "en" ? `Too many requests. Try again after ${time}.` : `요청이 많습니다. ${time} 이후 다시 시도해 주세요.`;
}

export function usePlayerRecords(platform: Platform, username: string, control: TimeFilter, focusId: string | null, playedAt?: number) {
  const client = useQueryClient();
  const { status } = useSession();
  const name = username.toLowerCase();
  const profile = useQuery({
    ...options,
    queryKey: ["profile", platform, name],
    // The provisional guest query client is replaced when a session resolves.
    enabled: status !== "loading",
    queryFn: ({ signal }) => getPlayerProfile(platform, username, signal),
  });
  const canonical = profile.data?.username || username;
  const key = ["games-list", platform, canonical.toLowerCase(), control];
  const historyOptions = (refresh: boolean) => infiniteQueryOptions({
    ...options,
    queryKey: key,
    initialPageParam: undefined as RecordCursor | undefined,
    queryFn: async ({ pageParam, signal }) => {
      const limit = Math.min(500, recordBatch + (pageParam?.seen.length ?? 0));
      const games = await getRecentGamesList(platform, canonical, control, limit, {
        untilMs: pageParam?.untilMs, refresh, signal,
      });
      return recordPage(games, pageParam);
    },
    getNextPageParam: (games, _, cursor) => nextRecordCursor(games, cursor),
  });
  const history = useInfiniteQuery({ ...historyOptions(false), enabled: !!profile.data });
  const rows = useMemo(() => {
    const pages = history.data?.pages;
    if (!pages) return [];
    return gameRows(pages.length === 1 ? pages[0] : pages.flat(), canonical);
  }, [canonical, history.data]);
  const focusIndex = focusId ? rows.findIndex(({ game }) => game.game_id === focusId) : -1;
  const { fetchNextPage, hasNextPage, isFetching, isError } = history;
  const missing = !!focusId && focusIndex === -1 && !!history.data && !isError;
  const searchNext = missing && playedAt === undefined && hasNextPage && history.data.pages.length === 1;
  useEffect(() => {
    if (searchNext && !isFetching) void fetchNextPage({ cancelRefetch: false });
  }, [searchNext, isFetching, fetchNextPage]);

  // A single historical game must not affect recent ratings or the pagination cursor.
  const lookup = missing && playedAt !== undefined;
  const target = useQuery({
    ...options,
    ...gameLookup(platform, canonical, control, focusId ?? "", playedAt),
    enabled: lookup,
  });
  const pinned = lookup && target.data ? gameRows([target.data], canonical)[0] : undefined;
  const finding = searchNext || (lookup && target.isPending);

  async function refreshHistory() {
    // Replace previously loaded pages only after a fresh first page succeeds.
    try {
      await client.infiniteQuery({ ...historyOptions(true), staleTime: 0, pages: 1 });
    } catch {
      // The history query exposes this error to the retry and cooldown controls.
      return;
    }
    await client.invalidateQueries({ queryKey: key.slice(0, 3), type: "inactive", refetchType: "none" });
    await client.invalidateQueries({ queryKey: ["statistics", platform, canonical] });
  }

  function refresh() {
    if (profile.isFetching || history.isFetching) return;
    void profile.refetch();
    if (profile.data) void refreshHistory();
  }

  function retry() {
    if (profile.isError) void profile.refetch();
    if (history.isFetchNextPageError) void history.fetchNextPage();
    else if (history.isRefetchError) void refreshHistory();
    else if (history.isError) void history.refetch();
    if (lookup && target.isError) void target.refetch();
  }

  return { profile, history, rows, focusIndex, finding, pinned, target: lookup ? target : undefined, refresh, retry };
}

function mergeReviews(results: { data: ReviewIndexItem[] | undefined }[]) {
  const reviews = new Map<string, ReviewIndexItem>();
  for (const { data } of results) {
    if (data) for (const item of data) reviews.set(item.game_id, item);
  }
  return reviews;
}

export function useReviewedGames(platform: Platform, username: string, rows: RecordRow[], pinnedId?: string) {
  const { data, status } = useSession();
  const user = sessionUserKey(data);
  // Stable batches keep earlier pages cached when another 100 records are loaded.
  const pages = useMemo(() => {
    const ids: string[][] = [];
    for (let i = 0; i < rows.length; i++) {
      if (i % recordBatch === 0) ids.push([]);
      ids[ids.length - 1].push(rows[i].game.game_id);
    }
    if (pinnedId) {
      if (!ids.length) ids.push([]);
      ids[0].push(pinnedId);
    }
    return ids;
  }, [rows, pinnedId]);

  return useQueries({
    queries: status === "authenticated" && user ? pages.map((ids) => ({
      ...options,
      queryKey: ["reviewed-games", user, platform, username.toLowerCase(), ids],
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const token = await getBackendJwt();
        return token ? getMyReviewIndex(token, platform, username, ids, signal) : [];
      },
    })) : [],
    combine: mergeReviews,
  });
}
