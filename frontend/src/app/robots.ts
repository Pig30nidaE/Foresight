import type { MetadataRoute } from "next";
import { headers } from "next/headers";
import { ARENA_ORIGIN, DOCS_ORIGIN, isAdminHost, isArenaHost, isDocsHost } from "@/shared/lib/siteRoutes";

export default async function robots(): Promise<MetadataRoute.Robots> {
  const host = (await headers()).get("host");
  if (isAdminHost(host)) return { rules: { userAgent: "*", disallow: "/" } };
  const site = isDocsHost(host) ? DOCS_ORIGIN : isArenaHost(host) ? ARENA_ORIGIN : "https://fsight.app";
  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        disallow: ["/api/"],
      },
    ],
    sitemap: `${site}/sitemap.xml`,
  };
}
