export interface GameSummaryItem {
  game_id: string;
  platform: "chess.com" | "lichess";
  white: string;
  black: string;
  result: "win" | "loss" | "draw";
  time_class: string;
  opening_eco: string | null;
  opening_name: string | null;
  pgn: string | null;
  played_at: string | null;
  url: string | null;
  rating_white: number | null;
  rating_black: number | null;
  rated: boolean | null;
  final_fen: string | null;
  rating_change: number | null;
  accuracy: number | null;
  review_proof: string | null;
  cp_evals: (number | null)[] | null;
}

// ────────────────────────────────────────────
// Stats (MVP 섹션 1, 2)
// ────────────────────────────────────────────
export interface FirstMoveEntry {
  eco: string;
  first_move_category: string;
  games: number;
  wins: number;
  losses: number;
  draws: number;
  win_rate: number;
}

export interface OpeningGame {
  url: string;
  result: "win" | "loss" | "draw";
  opening_name: string;
  played_at: string | null;
  white: string | null;
  black: string | null;
}

export interface OpeningTreeNode {
  eco_prefix: string;
  name: string;
  games: number;
  wins: number;
  losses: number;
  draws: number;
  win_rate: number;
  top_games?: OpeningGame[];
  children?: OpeningTreeNode[];
}

export interface BestWorstOpenings {
  best: { eco: string; name: string; win_rate: number; games: number } | null;
  worst: { eco: string; name: string; win_rate: number; games: number } | null;
  all: Array<{
    eco: string;
    name: string;
    games: number;
    win_rate: number;
    wins: number;
    losses: number;
    draws: number;
  }>;
}

// ────────────────────────────────────────────
// 시간 압박 분석
// ────────────────────────────────────────────
export interface TimePressurePhase {
  phase: "opening" | "middlegame" | "endgame";
  moves: number;
  pressure_moves: number;
  pressure_ratio: number;
  avg_time_spent: number | null;
}

export interface TimePressurePerMove {
  move_number: number;
  games: number;
  pressure_pct: number;
  avg_time_spent: number | null;
}

/** Lichess 분석(judgment)이 붙은 '시간 압박' 수에 대한 요약 */
export interface UnderPressureQuality {
  pressure_moves: number;
  judged_moves: number;
  blunders: number;
  mistakes: number;
  inaccuracies: number;
  severe_under_pressure_ratio: number;
  blunder_under_pressure_ratio: number;
}

export interface TimePressureOverallBlock {
  total_moves: number;
  pressure_moves: number;
  pressure_ratio: number;
  avg_time_spent: number | null;
  under_pressure_quality?: UnderPressureQuality;
}

export interface TimePressureStats {
  total_games: number;
  games_with_clock: number;
  overall: Record<string, TimePressureOverallBlock>;
  by_phase: TimePressurePhase[];
  per_move: TimePressurePerMove[];
  pressure_threshold_seconds?: number;
  pressure_threshold_mode?: string;
}
