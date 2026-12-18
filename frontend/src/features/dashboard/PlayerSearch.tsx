"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Bookmark, ChevronDown, Search } from "lucide-react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { useSavedPlayers } from "./useSavedPlayers";
import styles from "./player-search.module.css";

type PlayerSearchProps = {
  showTimeClass?: boolean;
  showBookmarks?: boolean;
  onNavigate?: () => void;
};

function SavedPlayers({ onNavigate }: Pick<PlayerSearchProps, "onNavigate">) {
  const { players } = useSavedPlayers();
  const { language } = useSettings();
  if (!players.length) return null;
  return <nav className={styles.saved} aria-label={language === "ko" ? "저장한 플레이어" : "Saved players"}>
    {players.map(({ platform, username }) => <Link key={`${platform}/${username}`} href={{ pathname: "/dashboard", query: { platform, username } }} onClick={onNavigate}>
      <Bookmark size={16} aria-hidden />{username}<small>{platform === "lichess" ? "Lichess" : "Chess.com"}</small>
    </Link>)}
  </nav>;
}

export default function PlayerSearch({ showTimeClass, showBookmarks, onNavigate }: PlayerSearchProps) {
  const { language } = useSettings();
  const ko = language === "ko";
  const router = useRouter();
  const [expanded, setExpanded] = useState(false);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const username = String(form.get("username")).trim();
    if (!username) {
      event.currentTarget.querySelector("input")?.focus();
      return;
    }
    const params = new URLSearchParams({ platform: String(form.get("platform")), username });
    if (form.get("timeClass")) params.set("timeClass", String(form.get("timeClass")));
    setExpanded(false);
    onNavigate?.();
    router.push(`/dashboard?${params}`);
  };
  const prompt = ko ? "플레이어 닉네임 검색" : "Search by username";
  return <div className={styles.root}
    onKeyDown={event => { if (event.key === "Escape") setExpanded(false); }}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false); }}>
    <form onSubmit={submit} role="search" action="/dashboard">
      <div className={styles.search}>
        <label className={styles.platform}>
          <select name="platform" aria-label={ko ? "플랫폼" : "Platform"}>
            <option value="chess.com">Chess.com</option>
            <option value="lichess">Lichess</option>
          </select>
          <ChevronDown aria-hidden size={15} />
        </label>
        <input name="username" type="search" enterKeyHint="search" aria-label={prompt} placeholder={prompt} required autoComplete="off"
          onFocus={event => setExpanded(!event.currentTarget.value)} onChange={event => setExpanded(!event.currentTarget.value)} />
        <button type="submit" aria-label={ko ? "전적 검색" : "Find games"}><Search size={20} aria-hidden /></button>
      </div>
      {showTimeClass && <label className={styles.time}>{ko ? "대국 방식" : "Time control"}
        <select name="timeClass" defaultValue="blitz">
          <option value="">{ko ? "종합" : "All"}</option>
          <option value="rapid">{ko ? "래피드" : "Rapid"}</option>
          <option value="blitz">{ko ? "블리츠" : "Blitz"}</option>
          <option value="bullet">{ko ? "불릿" : "Bullet"}</option>
          <option value="classical">{ko ? "클래시컬" : "Classical"}</option>
        </select>
      </label>}
    </form>
    {showBookmarks && expanded && <SavedPlayers onNavigate={onNavigate} />}
  </div>;
}
