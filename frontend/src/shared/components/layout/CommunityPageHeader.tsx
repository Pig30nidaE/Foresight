"use client";

import Link from "next/link";
import { BookOpen, MessageSquare } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";

export default function CommunityPageHeader({ variant }: { variant: "forum" | "board" }) {
  const { t } = useTranslation();
  const board = variant === "board";
  return (
    <header className={`flex min-h-[86px] items-center justify-between gap-2 border-b ${board ? "border-chess-analysis/20" : "border-chess-border"}`}>
      {board
        ? <span className="text-xl font-bold tracking-[-.005em] sm:text-[29px] [font-family:var(--font-display)]">Community</span>
        : <h1 className="text-2xl font-bold tracking-[-1px] sm:text-[34px]">{t("nav.forum")}</h1>}
      <nav aria-label="Community" className={`flex gap-1 rounded-[9px] p-1 ${board ? "bg-chess-analysis/[.07]" : "bg-chess-elevated"}`}>
        {(["board", "forum"] as const).map((section) => {
          const Icon = section === "board" ? MessageSquare : BookOpen;
          return (
            <Link key={section} aria-current={section === variant ? "page" : undefined} href={`/${section}`}
              className="flex min-h-[38px] items-center justify-center gap-2 rounded-md px-2 text-sm font-medium text-chess-analysis aria-[current]:bg-chess-analysis aria-[current]:font-bold aria-[current]:text-chess-surface sm:w-[104px] sm:gap-2.5 sm:text-[15px]">
              <Icon size={15} className="hidden min-[380px]:block" aria-hidden />
              {t(section === "board" ? "nav.board" : "nav.forum")}
            </Link>
          );
        })}
      </nav>
    </header>
  );
}
