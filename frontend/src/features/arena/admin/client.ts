import type { ArenaModel, MatchPage, ModelProfileInput, ModelRegistrationInput, ModelRuntimeInput, Provider, RulesDocument, Schedule, ScheduleInput, SchedulePage } from "../data/types";

export type OpeningSchedule = {
  frequency: "off" | "once" | "weekly" | "monthly";
  start_at: string | null;
};

export type OpeningJob = {
  status: "idle" | "running" | "succeeded" | "failed" | "interrupted";
  trigger: "manual" | "scheduled" | null;
  started_at: string | null;
  finished_at: string | null;
  last_success: string | null;
  next_run_at: string | null;
  schedule: OpeningSchedule;
};

type RankedOpening = { name: string; eco: string; games: number; rank: number; since: string; until: string; moves: string[] };

export type AdminProviderStatus = {
  id: Provider;
  label: string;
  key_env: string;
  key_configured: boolean;
  docs_url: string;
  discovery: boolean;
};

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

export const ADMIN_SESSION_ENDED = "arena-admin-session-ended";

async function adminRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/arena-admin${path}`, {
    ...init,
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    cache: "no-store",
  }).catch(error => {
    if (error instanceof TypeError) throw new Error("네트워크 연결을 확인하고 다시 시도해 주세요.", { cause: error });
    throw error;
  });
  if (!response.ok) {
    if (response.status === 401 && path !== "/session") {
      window.dispatchEvent(new Event(ADMIN_SESSION_ENDED));
    }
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
  openingPool: (signal?: AbortSignal) => adminRequest<{ job: OpeningJob; ranking: RankedOpening[] }>("/openings", { signal }),
  collectOpenings: () => adminRequest<OpeningJob>("/openings", { method: "POST", body: "{}" }),
  scheduleOpenings: (schedule: OpeningSchedule) => adminRequest<OpeningJob>("/openings", { method: "PUT", body: JSON.stringify(schedule) }),
  listModels: (signal?: AbortSignal) => adminRequest<{ models: ArenaModel[] }>("/models", { signal }),
  getRules: (signal?: AbortSignal) => adminRequest<RulesDocument>("/rules", { signal }),
  discoverModels: (provider: Provider, signal?: AbortSignal) => adminRequest<{ models: { api_model_id: string }[] }>(`/providers/${encodeURIComponent(provider)}/models`, { signal }),
  listMatches: (status: string, limit: number, offset: number, signal?: AbortSignal) => adminRequest<MatchPage>(`/matches?status=${encodeURIComponent(status)}&limit=${limit}&offset=${offset}`, { signal }),
  cancelMatch: (id: string) => adminRequest<{ status: "interrupted" }>(`/matches/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" }),
  updateModel: (id: string, profile: ModelProfileInput) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(profile) }),
  registerModel: (model: ModelRegistrationInput) => adminRequest<ArenaModel>("/models", { method: "POST", body: JSON.stringify(model) }),
  updateModelRuntime: (id: string, runtime: Pick<ModelRuntimeInput, "reasoning_effort">) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}/runtime`, { method: "PUT", body: JSON.stringify(runtime) }),
  updateModelActivation: (id: string, active: boolean) => adminRequest<ArenaModel>(`/models/${encodeURIComponent(id)}/activation`, { method: "PUT", body: JSON.stringify({ active }) }),
  updateRules: (document: RulesDocument) => adminRequest<RulesDocument>("/rules", { method: "PUT", body: JSON.stringify(document) }),
  listSchedules: (limit: number, offset: number, signal?: AbortSignal) => adminRequest<SchedulePage>(`/schedules?limit=${limit}&offset=${offset}`, { signal }),
  createSchedule: (schedule: ScheduleInput) => adminRequest<Schedule>("/schedules", { method: "POST", body: JSON.stringify(schedule) }),
  updateSchedule: (id: string, schedule: ScheduleInput) => adminRequest<Schedule>(`/schedules/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(schedule) }),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "요청에 실패했습니다. 다시 시도해 주세요.";
}
