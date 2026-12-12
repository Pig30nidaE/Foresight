import type { Metadata } from "next";
import { headers } from "next/headers";
import { ARENA_HOST_HEADER, ARENA_ORIGIN, siteBaseForHost } from "@/shared/lib/siteRoutes";
import ArenaShell from "./ArenaShell";

export const metadata: Metadata = {
  metadataBase: new URL(ARENA_ORIGIN),
  title: { absolute: "Foresight Arena", template: "%s · Foresight Arena" },
  description: "AI 모델의 체스 대국과 실시간 엔진 분석을 관전하세요.",
  openGraph: { siteName: "Foresight Arena", title: "Foresight Arena", url: ARENA_ORIGIN, type: "website" },
};

export default async function ArenaLayout({ children }: { children: React.ReactNode }) {
  const requestHeaders = await headers();
  return <ArenaShell subdomain={requestHeaders.get(ARENA_HOST_HEADER) === "1"} docsBase={siteBaseForHost(requestHeaders.get("host"), "docs")}>{children}</ArenaShell>;
}
