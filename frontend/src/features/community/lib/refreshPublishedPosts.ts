import type { QueryClient, QueryFilters } from "@tanstack/react-query";

// A forum article is also a live bookmark, an import source and a study card.
// Drafts being edited and authenticated post details have their own lifecycle.
export function refreshPublishedPosts(client: QueryClient, board: boolean, deleted = false) {
  const predicate: QueryFilters["predicate"] = ({ queryKey: [scope, group] }) => {
    if (scope === "my-activity" || scope === "visitor-profile") return true;
    if (scope === "community" && group === "import") return true;
    if (board) return scope === "community" && (group === "board" || group === "related");
    if (scope === "published-studies" || (scope === "lab" && group === "forum")) return true;
    return scope === "community" && group === "forum";
  };
  // Do not show a deleted article while the destination page refetches.
  if (deleted) client.removeQueries({ predicate, type: "inactive" });
  if (!board) void refreshSavedArticles(client);
  void client.invalidateQueries({ predicate });
}

export function refreshSavedArticles(client: QueryClient) {
  // A removed bookmark or a consumed draft must not flash on another shelf.
  const queryKey = ["community", "saved"];
  client.removeQueries({ queryKey, type: "inactive" });
  return client.invalidateQueries({ queryKey });
}
