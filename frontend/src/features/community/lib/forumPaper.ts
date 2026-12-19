import type { Paper } from "../api";

export const FORUM_TITLE_LIMIT = 200;
export const FORUM_BODY_LIMIT = 50_000;
export const PAPER_LIMITS = { opening: 150, note: 1000, notes: 400, variation: 2000 } as const;

// Imported PGN metadata bypasses the editor's native maxlength constraints.
// Count code points like the API, without splitting a potentially long note.
function exceeds(value: string, limit: number) {
  if (value.length <= limit) return false;
  for (let i = 0; i < value.length; i++) {
    if (--limit < 0) return true;
    if (value.codePointAt(i)! > 0xffff) i++;
  }
  return false;
}

export function paperLimitError(paper: Paper, ko: boolean, position: (ply: number) => string) {
  if (exceeds(paper.opening, PAPER_LIMITS.opening)) {
    return ko ? "오프닝 이름은 150자까지 입력할 수 있습니다." : "Opening names can contain up to 150 characters.";
  }
  if (exceeds(paper.variation, PAPER_LIMITS.variation)) {
    return ko ? "대안 수순은 2,000자까지 입력할 수 있습니다." : "The alternative line can contain up to 2,000 characters.";
  }
  let count = 0;
  for (const key in paper.notes) {
    if (++count > PAPER_LIMITS.notes) {
      return ko ? "주석은 400개까지 입력할 수 있습니다." : "Use up to 400 move notes.";
    }
    if (paper.notes[key].includes("\0")) {
      const move = position(Number(key));
      return ko ? `${move} 주석에서 널 문자(U+0000)를 제거하세요.` : `${move}: remove the null character (U+0000) from this note.`;
    }
    if (exceeds(paper.notes[key], PAPER_LIMITS.note)) {
      const move = position(Number(key));
      return ko ? `${move} 주석은 1,000자까지 입력할 수 있습니다.` : `${move}: shorten this note to 1,000 characters.`;
    }
  }
}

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
  const position = `/lab/analysis?${new URLSearchParams({ fen })}`;
  if (!pgn || pgn.length >= 3500) return position;
  // UTF-8 annotations expand during percent encoding. Leave room for routing
  // parameters in an 8 KiB request line, just as for a long game.
  const replay = `${position}&${new URLSearchParams({ pgn, ply: String(ply ?? 0) })}`;
  return replay.length <= 7500 ? replay : position;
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
