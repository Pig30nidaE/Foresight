"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { Bookmark, RefreshCw, Search } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import type { Platform, PlayerProfile } from "@/shared/types";
import { controlIcons, controls, dashboardHref, type TimeFilter } from "../records";
import { samePlayer, useSavedPlayers } from "../useSavedPlayers";
import styles from "../records.module.css";

function playerDetail(profile: PlayerProfile, language: string) {
  const region = profile.country?.toUpperCase();
  const country = region && /^[A-Z]{2}$/.test(region)
    ? new Intl.DisplayNames([language], { type: "region" }).of(region) : profile.country;
  const joined = Number(profile.joined);
  const year = joined ? new Date(profile.platform === "lichess" ? joined : joined * 1000).getUTCFullYear() : null;
  return [country, year && (language === "en" ? `Joined ${year}` : `${year}년 가입`)].filter(Boolean).join("   ·   ");
}

function LastUpdated({ updatedAt, busy }: { updatedAt: number; busy: boolean }) {
  const { language, t } = useTranslation();
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  const minutes = Math.floor((now - updatedAt) / 60_000);
  const en = language === "en";
  if (!busy && !updatedAt) return null;
  return <span role="status" className={styles.synced}>
    {busy ? t("dh.loading") : minutes <= 0 ? (en ? "Just updated" : "방금 갱신됨")
      : (en ? `Updated ${minutes} min ago` : `${minutes}분 전 갱신됨`)}
  </span>;
}

interface HeaderProps {
  platform: Platform;
  username: string;
  profile?: PlayerProfile;
  control: TimeFilter;
  busy: boolean;
  limited: boolean;
  updatedAt: number;
  refresh: () => void;
}

export default function RecordHeader({ platform, username, profile, control, busy, limited, updatedAt, refresh }: HeaderProps) {
  const { language, t } = useTranslation();
  const { players, toggle, ready, error } = useSavedPlayers();
  const saved = !!profile && players.some((player) => samePlayer(player, profile));
  const en = language === "en";
  const detail = profile && playerDetail(profile, language);
  const saveLabel = saved ? (en ? "Remove bookmark" : "북마크 해제") : (en ? "Bookmark player" : "플레이어 북마크");
  const refreshLabel = en ? "Refresh records" : "전적 갱신";
  return <>
    <header className={styles.header}>
      <div className={styles.identity}>
        <div className={styles.stamp}><Image unoptimized src="/chess/knight.png" width={48} height={64} alt="" /></div>
        <div className="min-w-0">
          <div className={styles.name}>
            <h1>{profile?.username ?? username}</h1>
            {profile && <button type="button" disabled={!ready} title={saveLabel} aria-label={saveLabel}
              aria-pressed={saved} onClick={() => toggle(profile)}>
              <Bookmark size={18} fill={saved ? "currentColor" : "none"} />
            </button>}
          </div>
          <div className={styles.details}>
            <strong>{platform === "lichess" ? "Lichess" : "Chess.com"}</strong>{detail && <span>/   {detail}</span>}
          </div>
          {error && <p role="alert" className="text-xs text-chess-loss">{en ? "Bookmarks need browser storage." : "북마크를 저장하려면 브라우저 저장 공간을 허용해 주세요."}</p>}
        </div>
      </div>
      <div className={styles.actions}>
        <Link href="/"><Search size={16} />{en ? "Find another player" : "다른 플레이어 검색"}</Link>
        <button type="button" aria-label={refreshLabel} title={refreshLabel} disabled={busy || limited} onClick={refresh}>
          <RefreshCw size={18} />
        </button>
      </div>
    </header>
    <div className={styles.tabs}>
      <nav aria-label={t("dh.filter.timeClass")}>
        <Link scroll={false} href={dashboardHref(platform, username)} aria-current={control === "all" ? "page" : undefined}>
          {en ? "All" : "종합"}
        </Link>
        {controls.map((time) => {
          const Icon = controlIcons[time];
          const count = profile?.[`games_${time}`];
          return <Link key={time} scroll={false} href={dashboardHref(platform, username, time)}
            title={count == null ? undefined : t("dh.gamesLoaded").replace("{n}", count.toLocaleString())}
            aria-current={control === time ? "page" : undefined}>
            <Icon size={16} />{t(`dh.tc.${time}`)}
          </Link>;
        })}
      </nav>
      <LastUpdated updatedAt={updatedAt} busy={busy} />
    </div>
  </>;
}
