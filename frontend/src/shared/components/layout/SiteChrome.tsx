"use client";

import { usePathname } from "next/navigation";
import Navbar from "./Navbar";
import SiteFooter from "./SiteFooter";
import AnalysisQueueDrawer from "@/features/dashboard/components/AnalysisQueueDrawer";
import { isArenaPath, isDocsPath } from "@/shared/lib/siteRoutes";

export default function SiteChrome({ children, arenaHost, docsHost, adminHost, chessProductionHost }: {
  children: React.ReactNode;
  arenaHost: boolean;
  docsHost: boolean;
  adminHost: boolean;
  chessProductionHost: boolean;
}) {
  const pathname = usePathname();
  if (pathname === "/auth/signin") return <div className="chess-site">{children}</div>;
  if (arenaHost || docsHost || adminHost || isArenaPath(pathname) || isDocsPath(pathname) || pathname === "/admin" || pathname.startsWith("/admin/")) return children;
  const home = pathname === "/";
  return <div className="chess-site">
    <Navbar chessProductionHost={chessProductionHost} />
    <main id="main-content" className="site-content" data-landing={home || undefined}>{children}</main>
    <SiteFooter compact={home} />
    <AnalysisQueueDrawer />
  </div>;
}
