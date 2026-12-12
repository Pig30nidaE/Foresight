export const ARENA_ORIGIN = "https://arena.fsight.app";
export const DOCS_ORIGIN = "https://docs.fsight.app";
export const ARENA_HOST_HEADER = "x-foresight-arena-host";
export const DOCS_HOST_HEADER = "x-foresight-docs-host";
export const ADMIN_HOST_HEADER = "x-foresight-admin-host";
export const CHESS_HOST_HEADER = "x-foresight-chess-host";

function hostname(host: string | null) {
  return host?.toLowerCase().split(":")[0] ?? "";
}

export function isArenaHost(host: string | null) {
  const name = hostname(host);
  return name === "arena.fsight.app" || name === "arena.localhost";
}

export function isDocsHost(host: string | null) {
  const name = hostname(host);
  return name === "docs.fsight.app" || name === "docs.localhost";
}

export function isAdminHost(host: string | null) {
  const match = host?.match(/^console\.localhost(?::(\d{1,5}))?$/i);
  return !!match && (!match[1] || (Number(match[1]) > 0 && Number(match[1]) <= 65535));
}

export function isChessProductionHost(host: string | null) {
  const name = hostname(host);
  return name === "fsight.app" || name === "www.fsight.app";
}

export function isArenaPath(path: string) {
  return path === "/arena" || path.startsWith("/arena/");
}

export function isDocsPath(path: string) {
  return path === "/docs" || path.startsWith("/docs/");
}

export function isDocsPage(path: string) {
  return path === "/models" || path === "/rules";
}

// Cross-site links retain the port on the supported local subdomains.
// Plain localhost also supports the path-based previews.
export function siteBaseForHost(host: string | null, site: "arena" | "docs") {
  const name = hostname(host);
  if (isChessProductionHost(host) || name === "arena.fsight.app" || name === "docs.fsight.app") {
    return site === "arena" ? ARENA_ORIGIN : DOCS_ORIGIN;
  }
  const local = host?.match(/^(?:arena|docs|console)\.localhost(?::(\d{1,5}))?$/i);
  if (local && (!local[1] || Number(local[1]) <= 65535)) {
    return `http://${site}.localhost${local[1] ? `:${local[1]}` : ""}`;
  }
  return `/${site}`;
}

// Only the Arena's public page routes are rewritten; assets, API and Chess
// routes are not captured by a broad subdomain wildcard.
export function arenaInternalPath(path: string) {
  return ["/", "/live", "/schedule", "/leaderboard", "/compare"].includes(path)
    ? `/arena${path === "/" ? "" : path}` : null;
}
