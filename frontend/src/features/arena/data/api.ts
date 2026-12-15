import api from "@/shared/lib/api";
import type { ArenaConfig, Benchmark, Match, PromptVariant, SeasonCheck, SeasonInput, SeasonSelection, Study, StudyMode } from "./types";

export const getArenaConfig = () => api.get<ArenaConfig>("/arena/config");
export const createSeason = (input: SeasonInput) => api.post<{ id: string }>("/arena/seasons", input);
export const verifySeason = (input: SeasonSelection) => api.post<SeasonCheck[]>("/arena/seasons/verify", input);
export const cancelSeason = (id: string) => api.post<{ cancelled: number }>(`/arena/seasons/${encodeURIComponent(id)}/cancel`, {});
export const getMatch = (id: string) => api.get<Match>(`/arena/matches/${encodeURIComponent(id)}`);
export const matchStreamUrl = (id: string, after: number) => `${String(api.defaults.baseURL || "").replace(/\/+$/, "")}/arena/matches/${encodeURIComponent(id)}/stream?after=${after}`;
export const createMatch = (input: { white: string; black: string; benchmark?: Benchmark; prompt_variant?: PromptVariant; max_calls: number; opening_source?: "popular_top30"; start_fen?: string; moves?: string[] }) => api.post<{ id: string }>("/arena/matches", input);
export const getStudy = (id: string) => api.get<Study>(`/arena/studies/${encodeURIComponent(id)}`);
export const createStudy = (input: { white: string; black: string; mode: StudyMode; benchmark?: Benchmark; prompt_variants?: PromptVariant[]; max_calls: number; opening_source?: string; openings?: { start_fen: string | null; moves: string[] }[] }) => api.post<{ id: string }>("/arena/studies", input);
