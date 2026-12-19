"use client";

import Image from "next/image";
import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import styles from "./chess-chrome.module.css";

export default function SiteFooter({ compact = false }: { compact?: boolean }) {
  const { language } = useSettings();
  return <footer className={styles.footer} data-compact={compact || undefined}>
    <div>
      <Link href="/" className={styles.copyright}>
        {!compact && <Image src="/chess/knight.png" width={15} height={20} alt="" />}© 2026 Foresight Chess
      </Link>
      <Link href="/policy?tab=terms">{language === "ko" ? "이용약관" : "Terms"}</Link>
      <Link href="/policy?tab=privacy">{language === "ko" ? "개인정보처리방침" : "Privacy"}</Link>
      {!compact && <a href="mailto:official@fsight.app">official@fsight.app</a>}
    </div>
  </footer>;
}
