import type { AdminLeague, ArenaModel, LeagueInput, MatchPage, OpeningChoice, ModelProfileInput, ModelRegistrationInput, ModelRuntimeInput, Provider, RulesDocument, Schedule, ScheduleInput, SchedulePage } from "../data/types";

export type AdminProviderStatus = {
  id: Provider;
  label: string;
  key_env: string;
  key_configured: boolean;
  docs_url: string;
  discovery: boolean;
};

export type UsagePeriod = "24h" | "7d" | "30d" | "all";
type UsageTotals = { requests: number; unmetered: number; input_tokens: number; output_tokens: number; cost_usd: number; unpriced: boolean };
export type ProviderUsage = UsageTotals & { provider: string; label: string; models: (UsageTotals & { model: string })[] };
export type Credit = { provider: string; amount_usd: number; since: string; spent_usd: number; remaining_usd: number; unpriced: boolean };
export type OllamaAccount = {
  range: "24h" | "7d" | "30d"; remaining_usd: number | null; allowance_usd: number | null; resets_at: string | null; purchased_usd: number | null;
  requests: number; cost_usd: number; models: { model: string; requests: number; cost_usd: number; input_tokens: number | null; output_tokens: number | null }[];
};
export type Usage = { period: UsagePeriod; providers: ProviderUsage[]; credits: Credit[]; ollama: OllamaAccount | { error: true } | null };

export class AdminApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

function validationMessage(detail: unknown) {
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return null;
  return detail.map((item: { loc?: unknown[]; msg?: string }) => {
    const field = Array.isArray(item?.loc) ? item.loc.slice(1).join(".") : "";
    return typeof item?.msg === "string" ? `${field ? `${field}: ` : ""}${item.msg}` : null;
  }).filter(Boolean).join(" · ") || null;
}

async function adminRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/arena-admin${path}`, {
    ...init,
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = validationMessage(body?.detail ?? body?.error ?? body?.message);
    throw new AdminApiError(detail ?? (response.status === 401 ? "세션이 만료되었습니다. 다시 로그인해 주세요." : `요청에 실패했습니다. (${response.status})`), response.status);
  }
  return response.json() as Promise<T>;
}

export const arenaAdmin = {
  login: (password: string) => adminRequest<{ authenticated: boolean }>("/session", { method: "POST", body: JSON.stringify({ password }) }),
  logout: () => adminRequest<{ authenticated: boolean }>("/session", { method: "DELETE" }),
  listProviders: (signal?: AbortSignal) => adminRequest<{ providers: AdminProviderStatus[] }>("/providers", { signal }),
  listModels: (signal?: AbortSignal) => adminRequest<{ models: ArenaModel[] }>("/models", { signal }),
  getRules: (signal?: AbortSignal) => adminRequest<RulesDocument>("/rules", { signal }),
  discoverModels: (provider: Provider, signal?: AbortSignal) => adminRequest<{ models: { api_model_id: string }[] }>(`/providers/${encodeURIComponent(provider)}/models`, { signal }),
  getUsage: (period: UsagePeriod, signal?: AbortSignal) => adminRequest<Usage>(`/usage?period=${period}`, { signal }),
  saveCredit: (provider: string, credit: { amount_usd: number | null; since: string }) => adminRequest<{ provider: string }>(`/credits/${encodeURIComponent(provider)}`, { method: "PUT", body: JSON.stringify(credit) }),
  listMatches: (status: string, limit: number, offset: number, signal?: AbortSignal) => adminRequest<MatchPage>(`/matches?status=${encodeURIComponent(status)}&limit=${limit}&offset=${offset}`, { signal }),
  cancelMatch: (id: string) => adminRequest<{ status: "interrupted" }>(`/matches/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" }),
  updateModel: (id: string, profile: ModelProfileInput) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(profile) }),
  registerModel: (model: ModelRegistrationInput) => adminRequest<ArenaModel>("/models", { method: "POST", body: JSON.stringify(model) }),
  updateModelRuntime: (id: string, runtime: Pick<ModelRuntimeInput, "reasoning_effort">) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}/runtime`, { method: "PUT", body: JSON.stringify(runtime) }),
  updateModelActivation: (id: string, active: boolean) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}/activation`, { method: "PUT", body: JSON.stringify({ active }) }),
  updateRules: (document: RulesDocument) => adminRequest<RulesDocument>("/rules", { method: "PUT", body: JSON.stringify(document) }),
  listLeagues: (signal?: AbortSignal) => adminRequest<{ leagues: AdminLeague[] }>("/leagues", { signal }),
  listOpenings: (signal?: AbortSignal) => adminRequest<{ openings: OpeningChoice[] }>("/openings", { signal }),
  createLeague: (league: LeagueInput) => adminRequest<AdminLeague>("/leagues", { method: "POST", body: JSON.stringify(league) }),
  updateLeague: (id: string, league: LeagueInput) => adminRequest<AdminLeague>(`/leagues/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(league) }),
  setLeagueStatus: (id: string, status: "running" | "paused") => adminRequest<AdminLeague>(`/leagues/${encodeURIComponent(id)}/status`, { method: "PUT", body: JSON.stringify({ status }) }),
  continueLeagueMatch: (id: string, match: string, action: "resume" | "replay") => adminRequest<AdminLeague>(`/leagues/${encodeURIComponent(id)}/matches/${encodeURIComponent(match)}/${action}`, { method: "POST", body: "{}" }),
  listSchedules: (limit: number, offset: number, signal?: AbortSignal) => adminRequest<SchedulePage>(`/schedules?limit=${limit}&offset=${offset}`, { signal }),
  createSchedule: (schedule: ScheduleInput) => adminRequest<Schedule>("/schedules", { method: "POST", body: JSON.stringify(schedule) }),
  updateSchedule: (id: string, schedule: ScheduleInput) => adminRequest<Schedule>(`/schedules/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(schedule) }),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "요청에 실패했습니다. 다시 시도해 주세요.";
}
