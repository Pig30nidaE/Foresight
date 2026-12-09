type ClockEvent = { seq: number; type: string; ply: number; at: string; data: Record<string, unknown> };
type Clock = { white: number; black: number; active: "white" | "black" | null };
export function clockSnapshot(events: ClockEvent[], selectedPly: number | null | undefined, now: number): Clock | null;
export function formatClock(ms: number): string;
