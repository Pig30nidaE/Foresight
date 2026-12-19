"use client";

import { useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ChartNoAxesCombined, Check, CircleAlert, Clock3, Hourglass, X } from "lucide-react";
import { useAnalysisQueue, type QueueItemStatus } from "../contexts/AnalysisQueueContext";
import { useTranslation, type I18nKey } from "@/shared/lib/i18n";
import { buildGameAnalysisHrefFromDashboard } from "@/shared/lib/gameAnalysisHref";

const icons = { queued: Clock3, analyzing: Hourglass, complete: Check, error: CircleAlert };
const labels: Record<QueueItemStatus, I18nKey> = {
  queued: "queue.waiting", analyzing: "queue.analyzing", complete: "queue.complete", error: "queue.error",
};

export default function AnalysisQueueDrawer() {
  const { t } = useTranslation();
  const router = useRouter();
  const { items, remove, clearCompleted } = useAnalysisQueue();
  const [open, setOpen] = useState(false);
  const launcher = useRef<HTMLButtonElement>(null);
  const id = useId();
  if (!items.length) return null;
  let active = 0;
  let completed = false;
  for (const item of items) {
    if (item.status === "queued" || item.status === "analyzing") active++;
    if (item.status === "complete") completed = true;
  }

  function close() {
    setOpen(false);
    launcher.current?.focus();
  }

  return <aside className="fixed right-4 bottom-4 z-50 flex flex-col-reverse items-end gap-2 text-chess-primary"
    aria-label={t("queue.title")} onKeyDown={(event) => { if (open && event.key === "Escape") close(); }}>
    <button ref={launcher} type="button" onClick={() => setOpen(!open)} aria-expanded={open}
      aria-controls={open ? id : undefined} title={t("queue.title")} aria-label={`${t("queue.title")} (${active}/${items.length})`}
      className="relative grid size-11 place-items-center rounded border border-chess-border bg-chess-surface text-chess-accent shadow-sm">
      <ChartNoAxesCombined size={20} />
      {active > 0 && <span className="absolute -right-1.5 -top-1.5 min-w-5 rounded-full bg-chess-accent px-1 text-center text-xs font-bold leading-5 text-chess-bg">{active}</span>}
    </button>
    {open && <div id={id} className="flex max-h-[min(420px,70dvh)] w-[min(350px,calc(100vw-32px))] flex-col rounded border border-chess-border bg-chess-surface shadow-lg">
      <header className="flex items-center gap-2 border-b border-chess-border px-3 py-1.5">
        <h2 className="mr-auto text-sm font-bold">{t("queue.title")} ({items.length})</h2>
        {completed && <button type="button" onClick={clearCompleted} className="min-h-9 text-xs text-chess-muted hover:text-chess-accent">{t("queue.clearDone")}</button>}
        <button type="button" onClick={close} aria-label={t("ga.close")} className="grid size-9 place-items-center"><X size={16} /></button>
      </header>
      <ul className="divide-y divide-chess-border overflow-y-auto overscroll-contain">
        {items.map((item) => {
          const Icon = icons[item.status];
          const count = item.status === "analyzing" && item.totalMoves > 0;
          const label = item.status === "analyzing" && item.phase
            ? t(item.phase === "preview" ? "review.previewProgress" : "review.refineProgress") : t(labels[item.status]);
          return <li key={item.id} className="flex items-center gap-2 px-3 py-1.5">
            <button type="button" className="flex min-w-0 flex-1 items-center gap-3 py-1.5 text-left hover:text-chess-accent" onClick={() => {
              router.push(buildGameAnalysisHrefFromDashboard(item.dashboardHref, item.gameId, item.depth));
              setOpen(false);
            }}>
              <Icon size={16} className={item.status === "error" ? "shrink-0 text-chess-loss" : "shrink-0 text-chess-analysis"} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm">{item.label}</span>
                <span className="block text-xs text-chess-muted">{label}{count && ` (${item.progress}/${item.totalMoves})`}</span>
                {count && <progress aria-label={label} className="block h-1 w-full accent-chess-accent" value={item.progress} max={item.totalMoves} />}
              </span>
            </button>
            <button type="button" onClick={() => remove(item.id)} aria-label={`${t("queue.remove")} · ${item.label}`}
              className="grid size-9 shrink-0 place-items-center text-chess-muted hover:text-chess-loss"><X size={14} /></button>
          </li>;
        })}
      </ul>
    </div>}
  </aside>;
}
