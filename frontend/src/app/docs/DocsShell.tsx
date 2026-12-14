"use client";

import { createContext, useContext, useEffect, useRef, useState, type ComponentProps, type ReactNode } from "react";
import Link from "next/link";
import { useSelectedLayoutSegment } from "next/navigation";
import { ArrowUpRight, BookOpen, Menu, Search, X } from "lucide-react";
import DocsSearch from "./DocsSearch";
import { docGroups, docHref, docs, type DocPage } from "./navigation";
import styles from "./docs.module.css";

const DocsRoutes = createContext({ base: "/docs", arenaBase: "/arena" });

export function DocsLink({ page, section, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { page: DocPage; section?: string }) {
  const { base } = useContext(DocsRoutes);
  return <Link href={docHref(base, page, section)} {...props} />;
}

export function DocsArenaLink({ path = "", ...props }: Omit<ComponentProps<"a">, "href"> & { path?: string }) {
  const { arenaBase } = useContext(DocsRoutes);
  return <a href={`${arenaBase}${path}`} {...props} />;
}

export default function DocsShell({ children, subdomain, arenaBase }: { children: ReactNode; subdomain: boolean; arenaBase: string }) {
  const base = subdomain ? "" : "/docs";
  const segment = useSelectedLayoutSegment();
  const current = segment ? `/${segment}` : "/";
  const [expanded, setExpanded] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const search = useRef<HTMLDialogElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);

  function openSearch() {
    if (!search.current || search.current.open) return;
    search.current.showModal();
    setSearchOpen(true);
  }

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (event.key.toLowerCase() !== "k" || !(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.defaultPrevented || event.isComposing) return;
      if (document.querySelector("dialog:modal")) return;
      event.preventDefault();
      openSearch();
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);

  return <DocsRoutes.Provider value={{ base, arenaBase }}>
    <div className={styles.shell} onKeyDown={event => {
      if (event.key === "Escape" && expanded && !search.current?.open) {
        setExpanded(false);
        toggle.current?.focus();
      }
    }}>
      <a href="#main-content" className={styles.skipLink}>본문으로 건너뛰기</a>
      <header className={styles.siteHeader}>
        <div className={styles.headerInner}>
          <DocsLink page="/" className={styles.brand} onNavigate={() => setExpanded(false)}>
            <BookOpen size={23} strokeWidth={1.6} aria-hidden="true" /><span>Foresight <strong>Docs</strong></span>
          </DocsLink>
          <button type="button" className={styles.searchTrigger} onClick={openSearch} aria-label="문서 검색" aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K">
            <Search size={17} aria-hidden="true" /><span>문서 검색</span><kbd aria-hidden="true">Ctrl / ⌘ K</kbd>
          </button>
          <DocsArenaLink className={styles.headerArena}>Arena <ArrowUpRight size={15} aria-hidden="true" /></DocsArenaLink>
          <button ref={toggle} type="button" className={`${styles.iconButton} ${styles.menuToggle}`} aria-controls="docs-navigation" aria-expanded={expanded}
            aria-label={expanded ? "문서 메뉴 닫기" : "문서 메뉴 열기"} onClick={() => setExpanded(value => !value)}>
            {expanded ? <X size={21} aria-hidden="true" /> : <Menu size={21} aria-hidden="true" />}
          </button>
        </div>
      </header>
      <div className={styles.frame}>
        <nav className={styles.sidebar} id="docs-navigation" data-expanded={expanded} aria-label="문서 메뉴">
          {docGroups.map(({ title, pages }) => <div className={styles.navGroup} key={title}>
            <p>{title}</p>
            <ul>{pages.map(page => <li key={page}>
              <DocsLink page={page} className={styles.navItem} aria-current={page === current ? "page" : undefined} onNavigate={() => setExpanded(false)}>
                {docs[page].title}
              </DocsLink>
            </li>)}</ul>
          </div>)}
          <DocsArenaLink className={`${styles.navItem} ${styles.mobileArena}`}>Arena <ArrowUpRight size={15} aria-hidden="true" /></DocsArenaLink>
        </nav>
        <main className={styles.main} id="main-content" tabIndex={-1}>{children}</main>
        <footer className={styles.footer}><span>Foresight Arena</span><a href="mailto:official@fsight.app">문의</a></footer>
      </div>
      <dialog ref={search} className={styles.searchDialog} aria-label="문서 검색" onClose={() => setSearchOpen(false)} onClick={event => {
        if (event.target === event.currentTarget) search.current?.close();
      }}>
        {searchOpen && <DocsSearch base={base} close={() => search.current?.close()} />}
      </dialog>
    </div>
  </DocsRoutes.Provider>;
}
