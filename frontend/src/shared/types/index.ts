// ============================================================
// 공용 타입 — 전 기능에서 공유
// ============================================================
export type Platform = "chess.com" | "lichess";
export type TimeClass = "bullet" | "blitz" | "rapid" | "classical";
export type GameResult = "win" | "loss" | "draw";

export interface PlayerProfile {
  username: string;
  platform: Platform;
  rating_rapid?: number;
  rating_blitz?: number;
  rating_bullet?: number;
  country?: string;
  avatar_url?: string;
  joined?: string;
  games_bullet?: number;
  games_blitz?: number;
  games_rapid?: number;
  games_classical?: number;
  rating_classical?: number;
  preferred_time_class?: string;
}

export interface GameSummary {
  game_id: string;
  platform: Platform;
  white: string;
  black: string;
  result: GameResult;
  time_class: TimeClass;
  opening_eco?: string;
  opening_name?: string;
  pgn?: string;
  played_at?: string;
  url?: string;
}

export interface OpeningStats {
  eco: string;
  name: string;
  games: number;
  wins: number;
  losses: number;
  draws: number;
  win_rate: number;
}

export interface PerformanceSummary {
  username: string;
  platform: Platform;
  time_class: TimeClass;
  total_games: number;
  wins: number;
  losses: number;
  draws: number;
  win_rate: number;
  top_openings: OpeningStats[];
}

// ─────────────────────────────────────────────
// Game review grades
// ─────────────────────────────────────────────

export type MoveTier = "theory" | "forced" | "insight" | "best" | "precise" | "solid" | "slip" | "mistake" | "collapse";

export interface ReviewLine {
  uci: string;
  san: string;
  cp: number | null;
  mate: number | null;
  rank: number;
  depth: number;
  wdl: { wins: number; draws: number; losses: number };
  expected_score: number;
  pv: string[];
  pv_san: string;
}

export interface AnalyzedMove {
  halfmove: number;
  move_number: number;
  color: "white" | "black";
  san: string;
  uci: string;
  fen_before: string;
  fen_after: string;
  top_moves: ReviewLine[];
  played: ReviewLine | null;
  expected_score_loss: number | null;
  quality_loss: number | null;
  refined: boolean;
  cp_loss: number | null;
  tier: MoveTier | null;
  user_move_rank: number;
  is_only_best: boolean;
  sacrifice_value: number;
  uncertainty: string | null;
}

// 개별 플레이어 분석 결과
export interface PlayerAnalysis {
  username: string;
  color: "white" | "black";
  total_moves: number;
  analyzed_moves: AnalyzedMove[];
  tier_counts: Record<MoveTier, number>;
  tier_percentages: Record<MoveTier, number>;
  unclassified_moves: number;
  avg_cp_loss: number | null;
  accuracy: number | null;
}

// 양쪽 플레이어 분석 응답
export interface BothPlayersAnalysis {
  game_id: string;
  depth: number;
  phase: ReviewPhase;
  engine: string;
  wdl_model: string;
  policy_version: string;
  nodes_budget: number;
  white_player: string;
  black_player: string;
  white_analysis: PlayerAnalysis;
  black_analysis: PlayerAnalysis;
  opening?: {
    eco?: string;
    name?: string;
    th_plies?: number;
    th_fullmoves?: number;
  };
}


// ─────────────────────────────────────────────
// SSE 스트리밍 분석 이벤트 타입
// ─────────────────────────────────────────────

export type ReviewPhase = "preview" | "refining";

export interface AnalysisSummary {
  username: string;
  color: "white" | "black";
  total_moves: number;
  accuracy: number | null;
  avg_cp_loss: number | null;
  tier_counts: Record<MoveTier, number>;
  tier_percentages: Record<MoveTier, number>;
  unclassified_moves: number;
}

export type AnalysisSSEEvent =
  | { type: "queued" }
  | {
      type: "init";
      total_moves: number;
      white_player: string;
      black_player: string;
      depth: number;
      preview_depth: number;
      opening?: BothPlayersAnalysis["opening"];
    }
  | { type: "phase"; phase: ReviewPhase; depth: number }
  | { type: "move"; data: AnalyzedMove }
  | {
      type: "preview_complete" | "complete";
      game_id: string;
      depth: number;
      engine: string;
      wdl_model: string;
      policy_version: string;
      nodes_budget: number;
      white: AnalysisSummary;
      black: AnalysisSummary;
      opening?: BothPlayersAnalysis["opening"];
    }
  | { type: "error"; message: string };
