import type { Metadata } from "next";
import { headers } from "next/headers";
import { DOCS_HOST_HEADER, DOCS_ORIGIN, siteBaseForHost } from "@/shared/lib/siteRoutes";
import DocsShell from "./DocsShell";

export const metadata: Metadata = {
  metadataBase: new URL(DOCS_ORIGIN),
  title: { absolute: "Foresight Docs", template: "%s · Foresight Docs" },
  description: "Foresight Arena 관전 가이드, 참가 모델, 대국 규칙과 공개 API를 한곳에서 확인하세요.",
  openGraph: { siteName: "Foresight Docs", title: "Foresight Docs", url: DOCS_ORIGIN, type: "website" },
};

export default async function DocsLayout({ children }: { children: React.ReactNode }) {
  const requestHeaders = await headers();
  return <DocsShell subdomain={requestHeaders.get(DOCS_HOST_HEADER) === "1"} arenaBase={siteBaseForHost(requestHeaders.get("host"), "arena")}>{children}</DocsShell>;
}
