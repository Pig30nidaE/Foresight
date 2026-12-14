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
  const baseUrl = "https://fsight.app";

  return [
    {
      url: baseUrl,
      lastModified: new Date(),
      changeFrequency: "weekly",
      priority: 1,
    },
    {
      url: `${baseUrl}/dashboard`,
      lastModified: new Date(),
      changeFrequency: "daily",
      priority: 0.9,
    },
    {
      url: `${baseUrl}/opening-tier`,
      lastModified: new Date(),
      changeFrequency: "weekly",
      priority: 0.8,
    },
  ];
}
