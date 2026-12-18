"use client";
import { useQuery } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import api from "@/shared/lib/api";
import type { ArenaConfig, ArenaModel, MatchPage, RulesDocument, SchedulePage, Study } from "./types";

function studyEnded(study?: Study) {
  return study?.matches.every(m => m.status !== "running" && m.status !== "queued");
}

export function useArenaStudy(id: string) {
  return useQuery({
    queryKey: ["arena", "study", id],
    enabled: !!id,
    queryFn: async ({ signal }) => (await api.get<Study>(`/arena/studies/${encodeURIComponent(id)}`, { signal })).data,
    gcTime: 0,
    retry: false,
    staleTime: query => studyEnded(query.state.data) ? Infinity : 0,
    refetchInterval: ({ state: { data, error } }) => {
      if (studyEnded(data)) return false;
      if (!error) return 3_000;
      const status = isAxiosError(error) ? error.response?.status : undefined;
      if (status && status < 500 && status !== 408 && status !== 429) return false;
      return status === 429 ? 60_000 : 10_000;
    },
  });
}

export function useArenaMatches({ limit = 40, offset = 0, active = false }: { limit?: number; offset?: number; active?: boolean | "all" } = {}) {
  return useQuery({ queryKey: ["arena", "matches", limit, offset, active], queryFn: async ({ signal }) => {
    // The server orders running games first. Only Live's selector needs every page.
    if (active !== "all") return (await api.get<MatchPage>("/arena/matches", { params: { limit, offset, active }, signal })).data;
    const matches: MatchPage["matches"] = [];
    let page: MatchPage;
    do {
      page = (await api.get<MatchPage>("/arena/matches", { params: { limit: 100, offset: matches.length, active: true }, signal })).data;
      matches.push(...page.matches);
    } while (page.has_more && page.matches.length);
    return { matches, has_more: false };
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
