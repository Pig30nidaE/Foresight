import type { ReportDrill } from "./types";

export const drillId = (drill: ReportDrill) => `mine:${drill.saved_game_id}:${drill.ply}`;
