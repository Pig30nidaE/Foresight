import type { Review } from "@/features/arena/data/types";
import type { SummaryIssue, SummaryLine, VariationMove } from "./variations.mjs";

export type Attempt = {
  attempt: number;
  text: string;
  requested?: boolean;
  chunks: { end: number; ms: number }[];
  analysis?: { lines: string[][]; comment?: string; rejected?: number };
};
export type EarlierTurn = { index: number; label: string; attempts: Attempt[] };
export type Branch = { id: string; moves: VariationMove[]; evidence?: SummaryLine | SummaryIssue; json?: string[] };
export type Choice = { id: string; move: VariationMove; status: "considering" | "preferred" | "rejected" | "played" | "alternative" };
export type Analysis = { candidates: Branch[]; sequence: Branch[]; references: Branch[]; notes: Branch[]; actual?: VariationMove; rejected: number; choices: Choice[] };
export type Cursor = { id: string | null; step: number; done: Record<string, number>; mode: "follow" | "queue" | "once" | "paused" | "rest" };
type Chip = { id: string; move: Pick<VariationMove, "uci" | "san">; status: Choice["status"] | "reviewing" | "reviewed" };
export function choiceFrame(analysis: Analysis, cursor: Cursor, active: string | undefined, answer: Chip["move"] | undefined, lit: number): { choices: Chip[]; remaining: number };
export function atReceipt(record: Attempt | undefined, index: number | null): Attempt | undefined;
export function analysisAt(rootFen: string, record?: Attempt, played?: string, review?: Review): Analysis;
export const initialCursor: Cursor;
export function frameFor(cursor: Cursor, analysis: Analysis, follow: boolean): { line?: Branch; step: number; running: boolean };
export function advance(cursor: Cursor, id: string, step: number, length: number): Cursor;
export function mentionsOf(history: EarlierTurn[], move: Pick<VariationMove, "san" | "uci">): EarlierTurn[];
