"use client";
import { useQuery } from "@tanstack/react-query";
import api from "@/shared/lib/api";
import type { ArenaConfig, ArenaModel, BoardMatch, League, LeagueSummary, MatchPage, ModelRecord, ModelRecordDetail, RecordClock, RulesDocument, SchedulePage } from "./types";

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
export function useArenaBoards() {
  return useQuery({ queryKey: ["arena", "boards"], queryFn: async ({ signal }) => (await api.get<{ matches: BoardMatch[] }>("/arena/matches/boards", { signal })).data.matches, refetchInterval: 2_000, staleTime: 0 });
}
export function useArenaLeagues() {
  return useQuery({ queryKey: ["arena", "leagues"], queryFn: async ({ signal }) => (await api.get<{ leagues: LeagueSummary[] }>("/arena/leagues", { signal })).data.leagues, refetchInterval: 15_000 });
}
export function useArenaLeague(id = "latest", refetchInterval = 3_000) {
  return useQuery({ queryKey: ["arena", "league", id], queryFn: async ({ signal }) => (await api.get<{ league: League | null }>(`/arena/leagues/${encodeURIComponent(id)}`, { signal })).data.league, refetchInterval, staleTime: 0 });
}
export function useArenaRecords(clock: RecordClock) {
  return useQuery({ queryKey: ["arena", "records", clock], queryFn: async ({ signal }) => (await api.get<{ models: ModelRecord[] }>("/arena/records", { params: { clock }, signal })).data.models, refetchInterval: 30_000 });
}
export function useArenaRecord(model: string, clock: RecordClock) {
  return useQuery({ queryKey: ["arena", "records", clock, model], queryFn: async ({ signal }) => (await api.get<ModelRecordDetail>(`/arena/records/${encodeURIComponent(model)}`, { params: { clock }, signal })).data, refetchInterval: 30_000 });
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
