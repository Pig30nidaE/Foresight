import api from "@/shared/lib/api";
import type { ArenaConfig, Benchmark, Match, PromptVariant, StudyMode } from "./types";

export const getArenaConfig = () => api.get<ArenaConfig>("/arena/config");
export const getMatch = (id: string, signal: AbortSignal) => api.get<Match>(`/arena/matches/${encodeURIComponent(id)}`, { signal });
export const matchStreamUrl = (id: string, after: number) => `${String(api.defaults.baseURL || "").replace(/\/+$/, "")}/arena/matches/${encodeURIComponent(id)}/stream?after=${after}`;
export const createMatch = (input: { white: string; black: string; benchmark?: Benchmark; prompt_variant?: PromptVariant; max_calls: number; opening_source?: "popular_top30"; start_fen?: string; moves?: string[] }) => api.post<{ id: string }>("/arena/matches", input);
export const createStudy = (input: { white: string; black: string; mode: StudyMode; benchmark?: Benchmark; prompt_variants?: PromptVariant[]; max_calls: number; opening_source?: string; openings?: { start_fen: string | null; moves: string[] }[] }) => api.post<{ id: string }>("/arena/studies", input);
