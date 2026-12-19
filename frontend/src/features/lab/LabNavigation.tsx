"use client";

import Link from "next/link";
import { useSelectedLayoutSegment } from "next/navigation";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { LabIcon } from "./LabIcon";
import styles from "./lab.module.css";

export const sections = [
  { slug: "puzzles", ko: "퍼즐", en: "Puzzles" },
  { slug: "analysis", ko: "분석", en: "Analysis" },
  { slug: "openings", ko: "오프닝", en: "Openings" },
  { slug: "lessons", ko: "레슨", en: "Lessons" },
] as const;

export function LabNavigation({ shortcuts = false }: { shortcuts?: boolean }) {
  const active = useSelectedLayoutSegment();
  const { language } = useSettings();
  if (!active && !shortcuts) return null;
  return (
    <nav className={shortcuts ? styles.shortcuts : styles.navigation} aria-label="Lab">
      {!shortcuts && <Link className={styles.brand} href="/lab"><LabIcon name="lab" />Lab</Link>}
      <div className={styles.links}>
        {sections.map(({ slug, ...label }) => (
          <Link key={slug} href={`/lab/${slug}`} aria-current={active === slug ? "page" : undefined}>
            <LabIcon name={shortcuts ? `home-${slug}` : slug} />{label[language]}
          </Link>
        ))}
      </div>
    </nav>
  );
}
