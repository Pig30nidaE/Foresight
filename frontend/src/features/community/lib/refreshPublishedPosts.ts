import type { QueryClient, QueryFilters } from "@tanstack/react-query";

// A forum article is also a live bookmark, an import source and a study card.
// Drafts being edited and authenticated post details have their own lifecycle.
export function refreshPublishedPosts(client: QueryClient, board: boolean, deleted = false) {
  const predicate: QueryFilters["predicate"] = ({ queryKey: [scope, group] }) => {
    if (scope === "my-activity" || scope === "visitor-profile") return true;
    if (board) return scope === "community" && group === "board";
    if (scope === "published-studies" || (scope === "lab" && group === "forum")) return true;
    return scope === "community" && (group === "forum" || group === "related" || group === "saved" || group === "import");
  };
  // Do not show a deleted article while the destination page refetches.
  if (deleted) client.removeQueries({ predicate, type: "inactive" });
  void client.invalidateQueries({ predicate });
}
