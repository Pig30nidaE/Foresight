export type TimeControl = { initial_ms: number; increment_ms: number };
export type Benchmark = "timed" | "strength";
export type PromptVariant = "baseline" | "uci" | "mixed" | "san" | "visual";
export type Provider = "openai" | "anthropic" | "google" | "groq" | "alibaba" | "nvidia" | "vercel" | "cerebras" | "lg" | "baze";
export type ReasoningEffort = "low" | "medium" | "high";
export type RuntimeModel = { id: string; provider: string; api_model_id: string; reasoning_effort: ReasoningEffort };
export type RegisteredModel = RuntimeModel & { active: boolean; enabled: boolean; reason: string | null };
export type ModelRegistrationInput = Omit<RuntimeModel, "id" | "provider"> & { provider: Provider; active: boolean };
export type ModelRuntimeInput = { reasoning_effort: ReasoningEffort; active: boolean };
type TokenCounts = { input_tokens: number; output_tokens: number };
export type ArenaConfig = {
  models: (RegisteredModel & { effort_options: ReasoningEffort[] })[];
  season_roster: { name: string; api_model_id: string; ids: string[] }[];
  start_allowed: boolean; max_calls: number; match_concurrency: number;
  settings: { time_control: TimeControl; prompt_variant: PromptVariant; token_reference: TokenCounts };
};
export type ArenaModel = RegisteredModel & { display_name: string; company: string; description: string; traits: string[]; released: string | null };
export type ModelProfileInput = Pick<ArenaModel, "display_name" | "company" | "description" | "traits" | "released">;
export type RulesDocument = { title: string; description: string; sections: { id: string; title: string; paragraphs: string[] }[] };
export type Schedule = { id: string; white: string; black: string; scheduled_at: string; status: "draft" | "published" | "cancelled"; note: string };
export type ScheduleInput = Omit<Schedule, "id">;
export type SchedulePage = { schedules: Schedule[]; has_more: boolean };
export type MatchSummary = { id: string; white: string; black: string; status: string; reason?: string; created_at: string; result: string | null; mode: string | null; benchmark?: Benchmark; prompt_variant?: PromptVariant; public_analysis?: boolean; time_control: TimeControl | null };
export type MatchPage = { matches: MatchSummary[]; has_more: boolean };
export type OpeningLabel = { name: string; eco: string };
export type OpeningDraw = OpeningLabel & { rank: number; games: number; since: string; until: string; line?: OpeningLabel };
export type ArenaEvent = { seq: number; type: string; ply: number; data: Record<string, unknown>; at: string; opening?: OpeningLabel };
export type Adjudication = { win_permille: number; consecutive_plies: number } & ({ rule: "stockfish-wdl-v1" } | { rule: "stockfish-decisive-v2"; min_board_ply: number; min_cp: number; min_material: number; max_mate: number });
export type Match = { id: string; white: string; black: string; model_settings?: { white: RuntimeModel; black: RuntimeModel }; start_fen: string; moves: string[]; opening_draw?: OpeningDraw; opening_positions?: (OpeningLabel | null)[]; max_calls: number; settings?: { review?: { engine: string } | null; adjudication?: Adjudication; benchmark?: Benchmark; prompt_variant?: PromptVariant; public_analysis?: boolean; time_control?: TimeControl | null; token_reference?: TokenCounts; token_budget?: TokenCounts }; status: string; events: ArenaEvent[]; season?: { id: string; name: string; round: number } };
export type SeasonSelection = { models: string[]; reasoning_efforts: Record<string, ReasoningEffort> };
export type SeasonCheck = { id: string; move: string | null; error: string | null; latency_ms: number };
export type SeasonInput = SeasonSelection & { name: string; legs: 1 | 2; concurrency: number; engine: boolean; max_calls: number; benchmark: Benchmark };
export type SeasonMatch = {
  id: string; round: number; white: string; black: string; status: "queued" | "running" | "completed" | "limit" | "interrupted";
  result: string | null; reason: string | null; opening: OpeningLabel; fen: string | null; last_move: string | null;
  evaluation: Pick<Review, "stage" | "cp" | "mate" | "wdl"> | { stage: "opening" } | { stage: "error" } | null;
};
export type Season = Omit<SeasonInput, keyof SeasonSelection> & {
  id: string; created_at: string; matches: SeasonMatch[];
  standings: { model: string; reasoning_effort: ReasoningEffort | null; played: number; wins: number; draws: number; losses: number; points: number }[];
};
export type SeasonList = {
  seasons: { id: string; name: string; created_at: string; total: number; finished: number; running: number; queued: number }[];
  has_more: boolean;
};
export type Review = { stage: "preview" | "final"; cp: number | null; mate: number | null; wdl: number[] | null; best_uci: string | null; pv: string[]; grade: string | null; expected_loss: number | null; forced: boolean; accuracy: number | null };
export type StudyMode = "paired" | "position";
export type Metrics = { first_attempts: number; legal_first_attempts: number; first_success_rate: number | null; first_attempt_errors: { format: number; illegal: number }; attempts: number; retries: number; retry_tokens: { input_tokens: number | null; output_tokens: number | null }; retry_estimated_cost: number | null; interrupted_turns: number; output_limit_failures: number; accepted_moves: number; calls_per_move: number | null; games: number; completed_games: number; completion_rate: number | null; cost_per_move: number | null; estimated_cost_per_move: number | null; cost_per_completed_game: number | null; estimated_cost_per_completed_game: number | null; latency_median_ms: number | null; latency_p95_ms: number | null; latency_samples: number; move_median_ms?: number | null; move_p95_ms?: number | null; move_samples?: number | null; queue_median_ms?: number | null; first_event_median_ms?: number | null; first_content_median_ms?: number | null; effective_tokens_per_second?: number | null; tokens: { input_tokens: number | null; output_tokens: number | null; reasoning_tokens: number | null; cached_input_tokens: number | null; cache_write_input_tokens: number | null }; cost: number | null; estimated_cost: number | null; accuracy: number | null; accuracy_samples: number; expected_loss: number | null; expected_loss_samples: number; large_mistakes: number; large_mistake_rate: number | null; rule_forfeits: number; wins: number; draws: number; losses: number; score: number | null; time_wins?: number; time_losses?: number; time_draws?: number };
export type Study = { id: string; mode: StudyMode; matches: Match[]; stats: { models: Record<string, Metrics>; variants?: Partial<Record<PromptVariant, Record<string, Metrics>>>; paired_score_model: string | null; paired_score_ci: { low: number | null; high: number | null; samples: number; method: string } | null; paired_opening_cost: number | null; paired_opening_estimated_cost: number | null; large_mistake_threshold: number } };
