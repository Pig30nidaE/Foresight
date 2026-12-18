"use client";

import Link from "next/link";
import { usePageLanguage } from "../settings/SettingsContext";

export default function Recovery({ digest, retry }: { digest?: string; retry?: () => void }) {
  const ko = usePageLanguage() === "ko";
  return <section className="mx-auto flex min-h-[60svh] flex-col items-center justify-center gap-5 px-4 text-center">
    <p className="font-mono text-sm text-chess-muted">{retry ? digest : "404"}</p>
    <h1 className="text-2xl font-bold text-chess-primary">{retry
      ? ko ? "페이지를 불러올 수 없습니다" : "Unable to load this page"
      : ko ? "페이지를 찾을 수 없습니다" : "Page not found"}</h1>
    <div className="flex items-center gap-5 text-sm font-semibold">
      {retry && <button type="button" className="rounded border border-chess-border px-4 py-2" onClick={retry}>{ko ? "다시 시도" : "Retry"}</button>}
      <Link className="text-chess-accent underline underline-offset-4" href="/">{ko ? "홈으로" : "Back to home"}</Link>
    </div>
  </section>;
}
