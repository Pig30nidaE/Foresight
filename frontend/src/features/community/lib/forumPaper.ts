export const FORUM_TITLE_LIMIT = 200;
export const FORUM_BODY_LIMIT = 50_000;

// Keep the published diagrams on the cream and wood squares from Chess sharing.
export const paperBoardSquares = {
  lightSquareStyle: { backgroundColor: "#f5f2e9" },
  darkSquareStyle: { backgroundColor: "#c49a6b" },
};

export function forumExcerpt(markdown: string): string {
  return markdown
    .replace(/^ {0,3}(?:#{1,6}|>|[-+*]|\d+\.)\s+/gm, "")
    .replace(/!?\[([^\]\n]*)\]\([^\n)]*\)/g, "$1")
    .replace(/```[^\n]*\n?|[*_~`]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}
