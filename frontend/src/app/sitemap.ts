import type { MetadataRoute } from "next";
import { headers } from "next/headers";
import { ARENA_ORIGIN, ARENA_PAGES, DOCS_ORIGIN, DOCS_PAGES, isAdminHost, isArenaHost, isDocsHost } from "@/shared/lib/siteRoutes";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const host = (await headers()).get("host");
  if (isAdminHost(host)) return [];
  if (isDocsHost(host)) return DOCS_PAGES.map(path => ({ url: DOCS_ORIGIN + path }));
  if (isArenaHost(host)) {
    return ARENA_PAGES.map(path => ({ url: ARENA_ORIGIN + path }));
  }
  const paths = ["", "/dashboard", "/lab", "/lab/puzzles", "/lab/analysis", "/lab/openings", "/lab/lessons", "/board", "/forum", "/policy"];
  return paths.map(path => ({ url: `https://fsight.app${path}` }));
}
