"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { signOut, useSession } from "next-auth/react";
import {
  ArrowUpRight, BookOpen, ChevronDown, ChevronRight, CircleHelp, ExternalLink,
  FileText, GitBranch, Grid2X2, History, LogOut, Megaphone, Menu, MessageSquare,
  MessagesSquare, Settings, Target, UserRound, X, type LucideIcon,
} from "lucide-react";
import PlayerSearch from "@/features/dashboard/PlayerSearch";
import { disposeAnalysisQueueForUserKey } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { useMyProfile } from "@/features/user-profile/useMyProfile";
import { clearBackendJwtCache } from "@/shared/lib/backendJwt";
import { ARENA_ORIGIN } from "@/shared/lib/siteRoutes";
import { useSettings } from "../settings/SettingsContext";
import SettingsModal from "../settings/SettingsModal";
import styles from "./chess-chrome.module.css";

type Item = [string, string, string, LucideIcon];
const lab: Item[] = [
  ["/lab/puzzles", "퍼즐", "Puzzles", Target], ["/lab/analysis", "분석", "Analysis", Grid2X2],
  ["/lab/openings", "오프닝", "Openings", GitBranch], ["/lab/lessons", "레슨", "Lessons", BookOpen],
];
const community: Item[] = [
  ["/board?category=notice", "공지사항", "Notices", Megaphone], ["/board?category=patch", "패치노트", "Patch notes", FileText],
  ["/board?category=question", "질문", "Questions", CircleHelp], ["/board?category=free", "자유", "General", MessageSquare],
  ["/forum", "포럼", "Forum", MessagesSquare],
];
const records: Item[] = [["/dashboard", "전적 검색", "Game history", History], ["/game-analysis", "게임 분석", "Game review", Grid2X2]];
const groups = [
  { name: "Home", href: "/", items: records },
  { name: "Lab", href: "/lab", items: lab },
  { name: "Community", href: "/board", items: community },
];

export default function Navbar({ chessProductionHost = false }: { chessProductionHost?: boolean }) {
  const { language } = useSettings();
  const ko = language === "ko";
  const { status, data: session } = useSession();
  const { data: me } = useMyProfile();
  const authenticated = status === "authenticated";
  const pathname = usePathname();
  const [open, setOpen] = useState("");
  const [settings, setSettings] = useState(false);
  const shell = useRef<HTMLElement>(null);
  const arena = chessProductionHost ? ARENA_ORIGIN : "/arena";
  const close = () => setOpen("");
  function focusMenuTrigger() {
    shell.current?.querySelector<HTMLElement>('[aria-expanded="true"]')?.focus({ preventScroll: true });
  }
  const account = authenticated ? "/mypage" : "/api/auth/signin?callbackUrl=%2Fpost-login";
  const name = !authenticated ? "Login" : me?.signup_completed === false ? (ko ? "가입하기" : "Sign up") : me?.display_name || (ko ? "내 프로필" : "My profile");

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!shell.current?.contains(event.target as Node)) close();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      focusMenuTrigger();
      close();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const links = (items: Item[]) => items.map(([href, korean, english, Icon]) =>
    <Link key={href} href={href} onClick={close} aria-current={href === pathname ? "page" : undefined}>
      <Icon size={17} aria-hidden />{ko ? korean : english}<ChevronRight size={14} aria-hidden />
    </Link>);
  const preferences = <>
    <button type="button" onClick={() => {
      // The menu item unmounts; let the dialog restore the surviving trigger.
      focusMenuTrigger();
      close();
      setSettings(true);
    }}><Settings size={17} aria-hidden />{ko ? "환경 설정" : "Preferences"}</button>
    {authenticated && <button type="button" onClick={() => {
      close();
      const key = sessionUserKey(session);
      if (key) disposeAnalysisQueueForUserKey(key);
      clearBackendJwtCache();
      void signOut({ callbackUrl: "/" });
    }}><LogOut size={17} aria-hidden />{ko ? "로그아웃" : "Sign out"}</button>}
  </>;
  const arenaLinks = links([[arena, "AI 대국", "Arena", ExternalLink], [`${arena}/compare`, "AI 비교", "Compare", ArrowUpRight]]);
  const hover = (name: string) => ({
    onPointerEnter: (event: React.PointerEvent) => { if (event.pointerType === "mouse") setOpen(name); },
    onPointerLeave: (event: React.PointerEvent) => { if (event.pointerType === "mouse") close(); },
    onBlur: (event: React.FocusEvent) => { if (!event.currentTarget.contains(event.relatedTarget)) close(); },
  });
  const toggle = (name: string) => setOpen(open === name ? "" : name);
  return <>
    <header ref={shell} className={styles.header}>
      <nav aria-label={ko ? "주 메뉴" : "Main navigation"} className={styles.nav}>
        {groups.map(({ name: group, href, items }) => <div key={group} className={styles.group} {...hover(group)}>
          <Link href={href} onClick={close} onKeyDown={event => { if (event.key === "ArrowDown") setOpen(group); }} aria-expanded={open === group}>{group}</Link>
          {group !== "Home" && <button type="button" aria-label={`${group} ${ko ? "메뉴" : "menu"}`}
            aria-expanded={open === group} onClick={event => {
              if (event.detail && window.matchMedia("(hover: hover)").matches) setOpen(group);
              else toggle(group);
            }}><ChevronDown size={15} /></button>}
          {open === group && <div className={`${styles.menu} ${group === "Home" ? styles.lookup : ""}`}>
            {group === "Home" && <PlayerSearch onNavigate={close} />}
            {links(items)}
            {group === "Home" && preferences}
          </div>}
        </div>)}
        <div className={styles.group} {...hover("Arena")}>
          <Link href={arena} onClick={close} aria-expanded={open === "Arena"} onKeyDown={event => { if (event.key === "ArrowDown") setOpen("Arena"); }}>Arena <ExternalLink size={14} aria-hidden /></Link>
          {open === "Arena" && <div className={styles.menu}>{arenaLinks}</div>}
        </div>
        <Link href="/" className={styles.mobileHome} onClick={close}>Home</Link>
        <Link className={styles.account} href={account} onClick={close} prefetch={false}>{name}</Link>
        <button type="button" className={styles.toggle} aria-label={ko ? "메뉴" : "Menu"} aria-expanded={open === "mobile"} onClick={() => toggle("mobile")}>
          {open === "mobile" ? <X size={22} /> : <Menu size={22} />}
        </button>
        {open === "mobile" && <div className={`${styles.menu} ${styles.mobile}`}>
          <PlayerSearch onNavigate={close} />
          {authenticated && links([["/mypage", "내 프로필", "My profile", UserRound]])}
          {links(records)}
          {groups.slice(1).map(group => <div key={group.name}>
            <Link href={group.href} className={styles.label} onClick={close}>{group.name}</Link>{links(group.items)}
          </div>)}
          {arenaLinks}{preferences}
        </div>}
      </nav>
    </header>
    <SettingsModal open={settings} onClose={() => setSettings(false)} />
  </>;
}
