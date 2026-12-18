"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import { useInfiniteQuery, useQueries, useQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { getMyReviewIndex, type ReviewIndexItem } from "@/features/user-profile/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform } from "@/shared/types";
import { gameLookup, getPlayerProfile, getRecentGamesList } from "./api";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { gameRows, nextRecordCursor, recordBatch, recordPage, type RecordCursor, type RecordRow, type TimeFilter } from "./records";
import type { GameSummaryItem } from "./types";

const options = { staleTime: 300_000, gcTime: 1_800_000, refetchOnWindowFocus: false, retry: false };

type ProviderResult = { error: unknown; errorUpdatedAt: number };

export function useProviderCooldown(results: readonly (ProviderResult | undefined)[]) {
  const { language } = useTranslation();
  const [expired, setExpired] = useState(0);
  let until = 0;
  for (const result of results) {
    if (!result || !axios.isAxiosError(result.error)) continue;
    const response = result.error.response;
    if (response?.status === 429 || response?.status === 503) {
      const seconds = Number(response.headers["retry-after"]) || 60;
      until = Math.max(until, result.errorUpdatedAt + seconds * 1000);
    }
  }
  useEffect(() => {
    if (!until) return;
    const timer = window.setTimeout(() => setExpired(until), Math.max(0, until - Date.now()));
    return () => window.clearTimeout(timer);
  }, [until]);
  if (until <= expired) return null;
  const time = new Date(until).toLocaleTimeString(language === "en" ? "en-US" : "ko-KR");
  return language === "en" ? `Too many requests. Try again after ${time}.` : `요청이 많습니다. ${time} 이후 다시 시도해 주세요.`;
}

export function usePlayerRecords(platform: Platform, username: string, control: TimeFilter, focusId: string | null, playedAt?: number) {
  const client = useQueryClient();
  const name = username.toLowerCase();
  const profile = useQuery({
    ...options,
    queryKey: ["profile", platform, name],
    queryFn: ({ signal }) => getPlayerProfile(platform, username, signal),
  });
  const canonical = profile.data?.username || username;
  const force = useRef(false);
  const key = ["games-list", platform, canonical.toLowerCase(), control];
  const history = useInfiniteQuery({
    ...options,
    queryKey: key,
    enabled: !!profile.data,
    initialPageParam: undefined as RecordCursor | undefined,
    queryFn: async ({ pageParam, signal }) => {
      const refresh = force.current;
      force.current = false;
      const limit = Math.min(500, recordBatch + (pageParam?.seen.length ?? 0));
      const games = await getRecentGamesList(platform, canonical, control, limit, {
        untilMs: pageParam?.untilMs, refresh, signal,
      });
      return recordPage(games, pageParam);
    },
    getNextPageParam: (games, _, cursor) => nextRecordCursor(games, cursor),
  });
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

  async function refresh() {
    if (profile.isFetching || history.isFetching) return;
    const reload = profile.refetch();
    if (profile.data) {
      // An explicit refresh starts at the newest game, not at a stale pagination cursor.
      client.setQueryData<InfiniteData<GameSummaryItem[]>>(key, (data) => data && data.pages.length > 1
        ? { pages: [data.pages[0]], pageParams: [undefined] } : data);
      force.current = true;
      const result = await history.refetch();
      if (result.isSuccess) {
        await client.invalidateQueries({ queryKey: key.slice(0, 3), type: "inactive", refetchType: "none" });
        await client.invalidateQueries({ queryKey: ["statistics", platform, canonical] });
      }
    }
    await reload;
  }

  return { profile, history, rows, focusIndex, finding, pinned, target: lookup ? target : undefined, refresh };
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
