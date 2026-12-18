export const FORUM_TITLE_LIMIT = 200;
export const FORUM_BODY_LIMIT = 50_000;

export const topics = ["tactics", "strategy", "opening", "endgame"] as const;
export const categories = ["notice", "patch", "question", "free"] as const;
export const articleKinds = ["research", "insight"] as const;

const labels = {
  research: ["연구", "Research"], insight: ["인사이트", "Insight"],
  tactics: ["전술", "Tactics"], strategy: ["전략", "Strategy"],
  opening: ["오프닝", "Opening"], endgame: ["엔드게임", "Endgame"],
  notice: ["공지사항", "Notices"], patch: ["패치노트", "Patch notes"],
  question: ["질문", "Questions"], free: ["자유게시판", "General"],
} as const;

export function label(key: keyof typeof labels, ko: boolean) {
  return labels[key][ko ? 0 : 1];
}

export function shortDate(value: string) {
  const date = new Date(value);
  return `${String(date.getMonth() + 1).padStart(2, "0")}.${String(date.getDate()).padStart(2, "0")}`;
}

export function analysisHref(fen: string, pgn?: string | null, ply?: number) {
  const params = new URLSearchParams({ fen });
  if (pgn && pgn.length < 3500) {
    params.set("pgn", pgn);
    params.set("ply", String(ply ?? 0));
  }
  return `/lab/analysis?${params}`;
}

export function forumExcerpt(markdown: string): string {
  return markdown
    .replace(/^[ \t]*\|.*$/gm, "")
    .replace(/^ {0,3}(?:#{1,6}|>|[-+*]|\d+\.)\s+/gm, "")
    .replace(/!?\[([^\]\n]*)\]\([^\n)]*\)/g, "$1")
    .replace(/```[^\n]*\n?|[*_~`]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}
