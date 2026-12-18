"use client";

import { useLoadingProgress } from "@/shared/hooks/useLoadingProgress";
import { useTranslation } from "@/shared/lib/i18n";

interface Props {
  title: string;
  desc?: string;
  isLoading?: boolean;
  progressPercent?: number;
}

export default function SectionHeader({ title, desc, isLoading = false, progressPercent }: Props) {
  const { t } = useTranslation();
  const percent = useLoadingProgress(isLoading, progressPercent);
  return <header className="mb-5 border-b border-chess-border pb-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-bold leading-snug text-chess-primary">{title}</h2>
      {isLoading && <span className="text-xs text-chess-muted" role="status">{t("dh.loading")}</span>}
    </div>
    {desc && <p className="mt-1.5 text-sm leading-relaxed text-chess-muted">{desc}</p>}
    {percent > 0 && <div className="mt-2 flex items-center gap-3 text-xs tabular-nums text-chess-muted">
      <progress aria-label={title} className="h-1 flex-1 accent-chess-accent" value={percent} max={100} />{percent}%
    </div>}
  </header>;
}
