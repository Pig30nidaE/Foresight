"use client";

import { useEffect, useRef, useState } from "react";
import { useModalDialog } from "@/shared/hooks/useModalDialog";
import { REVIEW_DEPTHS } from "@/shared/lib/gameAnalysisHref";
import { useTranslation } from "../../lib/i18n";
import { useSettings, type Language, type Settings, type Theme } from "./SettingsContext";

export default function SettingsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <SettingsDialog onClose={onClose} /> : null;
}

const inputClass = "w-full rounded border border-chess-border bg-chess-bg px-3 py-2 font-normal text-chess-primary";

function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { language, theme, stockfishDepth, applySettings } = useSettings();
  const { t } = useTranslation();
  const dialog = useModalDialog();
  const [changes, setChanges] = useState<Partial<Settings>>({});
  const [saved, setSaved] = useState<boolean | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  function edit(change: Partial<Settings>) {
    window.clearTimeout(timer.current);
    setSaved(null);
    setChanges(previous => ({ ...previous, ...change }));
  }

  return <dialog ref={dialog} aria-labelledby="settings-title" onCancel={onClose}
    onClick={event => { if (event.target === event.currentTarget) onClose(); }}
    className="mx-auto my-auto w-[min(22rem,100%-2rem)] rounded-lg border border-chess-border bg-chess-surface text-chess-primary shadow-lg backdrop:bg-black/35">
    <form className="grid gap-5 p-6 text-sm" onSubmit={event => {
      event.preventDefault();
      const stored = applySettings(changes);
      setSaved(stored);
      window.clearTimeout(timer.current);
      if (!stored) return;
      setChanges({});
      timer.current = window.setTimeout(onClose, 1600);
    }}>
      <h2 id="settings-title" className="text-lg font-bold">{t("settings.title")}</h2>
      <label className="grid gap-2 font-medium">{t("settings.language")}
        <select name="language" className={inputClass} value={changes.language ?? language}
          onChange={event => edit({ language: event.target.value as Language })}>
          <option value="ko">한국어</option><option value="en">English</option>
        </select>
      </label>
      <label className="grid gap-2 font-medium">{t("settings.theme")}
        <select name="theme" className={inputClass} value={changes.theme ?? theme}
          onChange={event => edit({ theme: event.target.value as Theme })}>
          <option value="light">{t("settings.theme.light")}</option><option value="dark">{t("settings.theme.dark")}</option>
        </select>
      </label>
      <label className="grid gap-2 font-medium">{t("settings.depth")}
        <select name="depth" className={inputClass} value={changes.stockfishDepth ?? stockfishDepth}
          onChange={event => edit({ stockfishDepth: Number(event.target.value) })}>
          {REVIEW_DEPTHS.map(depth => <option key={depth}>{depth}</option>)}
        </select>
        <span className="text-xs font-normal text-chess-muted">{t("settings.depthHint")}</span>
      </label>
      {saved === false && <p role="alert" className="text-chess-accent">{t("settings.temporary")}</p>}
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-chess-border pt-4">
        {saved && <span role="status" className="mr-auto text-chess-win">{t("settings.saved")}</span>}
        <button type="button" onClick={onClose} className="rounded px-4 py-2">{t("settings.cancel")}</button>
        <button type="submit" className="rounded bg-chess-accent px-4 py-2 font-semibold text-chess-bg">{t("settings.apply")}</button>
      </div>
    </form>
  </dialog>;
}
