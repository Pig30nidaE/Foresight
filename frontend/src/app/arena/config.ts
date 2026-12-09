export type TimeControl = { initial_ms: number; increment_ms: number };

export type ArenaConfig = {
  models: { id: string; enabled: boolean; reason: string | null }[];
  start_allowed: boolean;
  max_calls: number;
  settings: { time_control: TimeControl };
};

export function timeControlLabel({ initial_ms, increment_ms }: TimeControl) {
  const minutes = initial_ms / 60_000;
  return `각 모델 ${minutes}분 (${minutes}+${increment_ms / 1_000})`;
}
