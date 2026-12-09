"use client";

import { useEffect, useMemo, useRef } from "react";
import { createForesight } from "./prototype.js";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import "./style.css";
import "./interactions.css";
import "./refinement.css";

export function ChessClub({ screen, search = "" }: { screen: string; search?: string }) {
  const { language: locale, theme, setLanguage, setTheme } = useSettings();
  const root = useRef<HTMLDivElement>(null);
  const view = useMemo(() => createForesight(screen, new URLSearchParams(search), locale), [screen, search, locale]);

  useEffect(() => {
    const element = root.current;
    if (element) return view.connect(element);
  }, [view]);

  return <div ref={root} className="foresight-app" lang={locale} data-club-theme={theme}
    onClick={event => {
      const button = event.target instanceof Element ? event.target.closest("button") : null;
      const language = button?.dataset.locale;
      const appearance = button?.dataset.appearance;
      if (language === "en" || language === "ko") setLanguage(language);
      if (appearance === "light" || appearance === "dark") setTheme(appearance);
    }}
    dangerouslySetInnerHTML={{ __html: view.markup }} />;
}
