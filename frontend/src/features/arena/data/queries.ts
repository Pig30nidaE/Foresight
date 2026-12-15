"use client";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import api from "@/shared/lib/api";
import type { ArenaConfig, ArenaModel, MatchPage, RulesDocument, SchedulePage, Season, SeasonList } from "./types";

export function useSeasons() {
  return useInfiniteQuery({
    queryKey: ["arena", "seasons"],
    initialPageParam: 0,
    queryFn: async ({ signal, pageParam }) =>
      (await api.get<SeasonList>("/arena/seasons", { params: { offset: pageParam }, signal })).data,
    getNextPageParam: (page, _, offset) => page.has_more ? offset + page.seasons.length : undefined,
  });
}

export function useSeason(id: string) {
  return useQuery({
    queryKey: ["arena", "season", id],
    enabled: !!id,
    queryFn: async ({ signal }) => (await api.get<Season>(`/arena/seasons/${encodeURIComponent(id)}`, { signal })).data,
    refetchInterval: query => query.state.data?.matches.some(m => m.status === "running" || m.status === "queued") ? 2000 : false,
  });
}

export function useArenaMatches({ limit = 40, offset = 0, active = false }: { limit?: number; offset?: number; active?: boolean } = {}) {
  return useQuery({ queryKey: ["arena", "matches", limit, offset, active], queryFn: async ({ signal }) => {
    if (!active) return (await api.get<MatchPage>("/arena/matches", { params: { limit, offset, active }, signal })).data;
    const matches: MatchPage["matches"] = [];
    let page: MatchPage;
    do {
      page = (await api.get<MatchPage>("/arena/matches", { params: { limit: 100, offset: matches.length, active: true }, signal })).data;
      matches.push(...page.matches);
    } while (page.has_more && page.matches.length);
    return { matches: matches.sort((a, b) => Number(b.status === "running") - Number(a.status === "running")), has_more: false };
  }, refetchInterval: 5_000, staleTime: 3_000 });
}
export function useArenaConfig({ poll = false }: { poll?: boolean } = {}) {
  return useQuery({
    queryKey: ["arena", "config"],
    queryFn: async ({ signal }) => (await api.get<ArenaConfig>("/arena/config", { signal })).data,
    staleTime: 0,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
    refetchInterval: poll ? 5_000 : false,
  });
}
export function useArenaModels() {
  return useQuery({ queryKey: ["arena", "models"], queryFn: async ({ signal }) => (await api.get<{ models: ArenaModel[] }>("/arena/models", { signal })).data, staleTime: 0 });
}
export function useArenaRules() {
  return useQuery({ queryKey: ["arena", "rules"], queryFn: async ({ signal }) => (await api.get<RulesDocument>("/arena/rules", { signal })).data, staleTime: 0 });
}
export function useArenaSchedules({ limit = 40, offset = 0 }: { limit?: number; offset?: number } = {}) {
  return useQuery({ queryKey: ["arena", "schedules", limit, offset], queryFn: async ({ signal }) => (await api.get<SchedulePage>("/arena/schedules", { params: { limit, offset }, signal })).data, refetchInterval: 15_000, staleTime: 0 });
}
