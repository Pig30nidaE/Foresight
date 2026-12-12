"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowUpRight, BookOpen, ChevronDown, ChevronRight, Grid2X2 } from "lucide-react";
import { useArenaRules } from "@/features/arena/data/queries";
import styles from "./docs.module.css";

const DocsArenaBase = createContext("/arena");
export function useDocsArenaBase() { return useContext(DocsArenaBase); }

export default function DocsShell({ children, subdomain, arenaBase }: { children: ReactNode; subdomain: boolean; arenaBase: string }) {
  const base = subdomain ? "" : "/docs";
  const pathname = usePathname();
  const current = pathname.startsWith("/docs/") ? pathname.slice(5) : pathname;
  const [expanded, setExpanded] = useState(false);
  const { data: rules } = useArenaRules();
  const collapse = () => setExpanded(false);

  return <DocsArenaBase.Provider value={arenaBase}>
    <div className={styles.shell}>
      <aside className={styles.sidebar} data-expanded={expanded}>
        <div className={styles.sidebarBrand}>
          <Link href={`${base}/models`} onClick={collapse} className={styles.brand}>Foresight <span>Docs</span><small>DOCUMENTATION</small></Link>
          <button className={styles.sidebarToggle} type="button" aria-controls="docs-contents" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>목차 <ChevronDown size={16} aria-hidden="true" /></button>
        </div>
        <div className={styles.sidebarBody} id="docs-contents">
          <nav className={styles.sidebarNav} aria-label="문서 목차">
            <p className={styles.navLabel}>FORESIGHT ARENA</p>
            <Link className={styles.navItem} href={`${base}/models`} aria-current={current === "/models" ? "page" : undefined} onClick={collapse}><Grid2X2 size={17} aria-hidden="true" /><span>Models</span><ChevronRight size={14} aria-hidden="true" /></Link>
            {current === "/models" && <div className={styles.subNav}><a href="#roster" onClick={collapse}>참가 모델</a></div>}
            <Link className={styles.navItem} href={`${base}/rules`} aria-current={current === "/rules" ? "page" : undefined} onClick={collapse}><BookOpen size={17} aria-hidden="true" /><span>Rules</span><ChevronRight size={14} aria-hidden="true" /></Link>
            {current === "/rules" && rules && <div className={styles.subNav}>{rules.sections.map(section => <a href={`#${section.id}`} key={section.id} onClick={collapse}>{section.title}</a>)}</div>}
          </nav>
          <div className={styles.sidebarFooter}>
            <a className={styles.arenaLink} href={arenaBase}><span>Arena로 돌아가기</span><ArrowUpRight size={15} aria-hidden="true" /></a>
            <a href="mailto:official@fsight.app">official@fsight.app</a>
            <small>© 2026 Foresight</small>
          </div>
        </div>
      </aside>
      <main className={styles.main} id="main-content">{children}</main>
    </div>
  </DocsArenaBase.Provider>;
}
