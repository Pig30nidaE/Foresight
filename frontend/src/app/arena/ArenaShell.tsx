"use client";

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, type ComponentProps, type ReactNode } from "react";
import NextLink from "next/link";
import Image from "next/image";
import { usePathname, useRouter } from "next/navigation";
import styles from "./arena-site.module.css";

const ArenaBase = createContext("/arena");
const ArenaNavigate = createContext<(href: string) => boolean>(() => false);
const reducedMotion = "(prefers-reduced-motion: reduce)";

export function ArenaLink({ href, ...props }: Omit<ComponentProps<typeof NextLink>, "href" | "onNavigate"> & { href: string }) {
  const navigate = useContext(ArenaNavigate);
  return <NextLink {...props} href={href} onNavigate={event => {
    if (navigate(href)) event.preventDefault();
  }} />;
}

export function useArenaHref() {
  const base = useContext(ArenaBase);
  return useCallback((path: string) => (path === "/" ? base || "/" : `${base}${path}`), [base]);
}


const pages = [["Home", "/"], ["Live", "/live"], ["MultiView", "/multi"], ["League", "/league"], ["Schedule", "/schedule"], ["LeaderBoard", "/leaderboard"]] as const;

export default function ArenaShell({ children, subdomain, docsBase, chessBase }: {
  children: ReactNode;
  subdomain: boolean;
  docsBase: string;
  chessBase: string;
}) {
  const base = subdomain ? "" : "/arena";
  const pathname = usePathname();
  const router = useRouter();
  const current = pathname === "/arena" ? "/" : pathname.startsWith("/arena/") ? pathname.slice(6) : pathname;
  const home = current === "/";
  const contentRef = useRef<HTMLElement>(null);
  const animationRef = useRef<Animation | null>(null);
  const restoreTimer = useRef<number | null>(null);

  const clearTransition = useCallback(() => {
    if (restoreTimer.current !== null) window.clearTimeout(restoreTimer.current);
    restoreTimer.current = null;
    animationRef.current?.cancel();
    animationRef.current = null;
  }, []);

  useLayoutEffect(() => {
    clearTransition();
    const content = contentRef.current;
    if (content && !window.matchMedia(reducedMotion).matches && typeof content.animate === "function") {
      animationRef.current = content.animate(
        [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
        { duration: 320, easing: "cubic-bezier(.2,.7,.2,1)" },
      );
    }
    return clearTransition;
  }, [current, clearTransition]);

  useEffect(() => {
    const media = window.matchMedia(reducedMotion);
    const cancelForMotion = () => { if (media.matches) clearTransition(); };
    window.addEventListener("popstate", clearTransition);
    media.addEventListener("change", cancelForMotion);
    return () => {
      window.removeEventListener("popstate", clearTransition);
      media.removeEventListener("change", cancelForMotion);
    };
  }, [clearTransition]);

  const navigate = useCallback((href: string) => {
    const content = contentRef.current;
    const destination = new URL(href, window.location.href);
    // Query-only changes (match selection) and same-page anchors must not
    // interrupt the live board or scroll position.
    if (!content || destination.origin !== window.location.origin || destination.pathname === window.location.pathname ||
        window.matchMedia(reducedMotion).matches || typeof content.animate !== "function") {
      clearTransition();
      return false;
    }
    const opacity = getComputedStyle(content).opacity;
    clearTransition();
    const exit = content.animate(
      [{ opacity }, { opacity: 0 }],
      { duration: 150, easing: "ease-in", fill: "forwards" },
    );
    animationRef.current = exit;
    void exit.finished.then(() => {
      if (animationRef.current !== exit) return;
      router.push(href);
      // Restore the old page if the target is slow or navigation is cancelled.
      restoreTimer.current = window.setTimeout(clearTransition, 700);
    }, () => {}); // A newer navigation may cancel this animation.
    return true;
  }, [clearTransition, router]);
  const chessHome = chessBase || "/";
  const signIn = `${chessBase}/auth/signin`;
  return <ArenaBase.Provider value={base}>
    <ArenaNavigate.Provider value={navigate}>
    <div className={styles.shell} data-arena-home={home}>
      <header className={styles.header}>
        <div className={styles.navInner}>
          <nav aria-label="Arena" className={styles.nav}>
            {pages.map(([title, path]) => <ArenaLink key={path} href={path === "/" ? base || "/" : `${base}${path}`} aria-current={current === path || (current === "/compare" && path === "/live") || (current === "/records" && path === "/leaderboard") ? "page" : undefined}>{title}</ArenaLink>)}
            <a className={styles.docsLink} href={docsBase} target="_blank" rel="noopener noreferrer" aria-label="Docs (새 탭에서 열기)">Docs<span className={styles.externalIcon} aria-hidden="true" /></a>
          </nav>
          <a className={styles.login} href={signIn} title="Foresight Chess 로그인">Login</a>
        </div>
      </header>
      <main ref={contentRef} id="main-content" className={styles.content}>{children}</main>
      <footer className={styles.footer}>
        <div className={styles.footerInner}>
          <div><span title="Instagram 준비 중" aria-disabled="true"><Image src="/arena/instagram.svg" alt="Instagram" width={18} height={18} unoptimized /></span><a href="mailto:official@fsight.app">official@fsight.app</a></div>
          <div>
            <a href={`${docsBase}/privacy#terms`}>이용약관</a>
            <a href={`${docsBase}/privacy`}>개인정보처리방침</a>
            <a href={chessHome}>© 2026 Foresight Chess</a>
          </div>
        </div>
      </footer>
    </div>
    </ArenaNavigate.Provider>
  </ArenaBase.Provider>;
}
