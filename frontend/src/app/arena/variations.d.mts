export type VariationMove = { san: string; uci: string; from: string; to: string; fen: string };
export type SummaryLine = { source: "summary"; attempt: number; moves: VariationMove[]; excerpt: string; start: number; end: number; kind: "candidate" | "choice" | "hypothesis" };
export type SummaryIssue = { attempt: number; start: number; end: number; excerpt: string; kind: "rejected" | "unverified" | "threat"; message: string; squares: string[]; move?: VariationMove };
export function inspectSummary(rootFen: string, summaries: { attempt: number; text: string }[]): { lines: SummaryLine[]; issues: SummaryIssue[]; preferred?: string };
export function extractSummaryLines(rootFen: string, summaries: { attempt: number; text: string }[]): SummaryLine[];
export function validateVariation(rootFen: string, notation: string[]): VariationMove[];
