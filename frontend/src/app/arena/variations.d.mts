export type VariationMove = { san: string; uci: string; from: string; to: string; fen: string };
export type SummaryLine = { source: "summary"; attempt: number; moves: VariationMove[]; excerpt: string };
export function extractSummaryLines(rootFen: string, summaries: { attempt: number; text: string }[]): SummaryLine[];
export function validateVariation(rootFen: string, notation: string[]): VariationMove[];
