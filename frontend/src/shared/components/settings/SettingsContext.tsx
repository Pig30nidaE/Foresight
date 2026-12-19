"use client";

import {
  createContext,
  useContext,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useState,
  ReactNode,
} from "react";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { settingsKey } from "@/shared/lib/accountStorage";
import { parseReviewDepth } from "@/shared/lib/gameAnalysisHref";

export type Language = "ko" | "en";
export type Theme = "light" | "dark";

export interface Settings {
  language: Language;
  theme: Theme;
  stockfishDepth: number;
}

const DEFAULT_SETTINGS: Settings = {
  language: "ko",
  theme: "light",
  stockfishDepth: 12,
};

/**
 * 브라우저 로케일 기준 초기 언어 (IP/국가 아님 — OS·Safari/Chrome 언어 설정을 따름).
 * - 목록에서 가장 먼저 나오는 태그가 한국어(`ko`, `ko-KR`…)면 한국어
 * - 그 외 → 영어
 * Safari에서 영어로 보이게 하려면: 설정 → 언어 → English를 **맨 위**로 두기.
 */
export function inferLanguageFromNavigator(): Language {
  if (typeof navigator === "undefined") return DEFAULT_SETTINGS.language;
  const candidates = [
    navigator.language,
    ...(navigator.languages ?? []),
    // Safari/일부 환경에서 보조 (선호 언어 목록이 비었을 때)
    typeof Intl !== "undefined"
      ? Intl.DateTimeFormat().resolvedOptions().locale
      : "",
  ].filter((x): x is string => typeof x === "string" && x.length > 0);
  for (const tag of candidates) {
    const lower = tag.toLowerCase();
    if (lower === "ko" || lower.startsWith("ko-")) return "ko";
  }
  return "en";
}

function isLanguage(v: unknown): v is Language {
  return v === "ko" || v === "en";
}

function isTheme(v: unknown): v is Theme {
  return v === "light" || v === "dark";
}

function readPersistedSettings(storageKey: string): Settings | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return null;
    const o = JSON.parse(raw) as Record<string, unknown>;
    const language = isLanguage(o.language) ? o.language : DEFAULT_SETTINGS.language;
    const theme = isTheme(o.theme) ? o.theme : DEFAULT_SETTINGS.theme;
    const stockfishDepth = parseReviewDepth(o.stockfishDepth) ?? DEFAULT_SETTINGS.stockfishDepth;
    return { language, theme, stockfishDepth };
  } catch {
    return null;
  }
}

function writePersistedSettings(storageKey: string, settings: Settings, previousKey: string | null) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(settings));
    if (previousKey) localStorage.removeItem(previousKey);
    return true;
  } catch {
    return false;
  }
}

function legacySettingsKey(identity?: string | null) {
  const name = identity?.trim().toLowerCase();
  return name && name !== "guest" ? `foresight.user.settings.${encodeURIComponent(name)}` : null;
}

interface SettingsContextProps extends Settings {
  applySettings: (changes: Partial<Settings>) => boolean;
}

const SettingsContext = createContext<SettingsContextProps | undefined>(undefined);

// Route errors can also render outside the signed-in site providers.
export function usePageLanguage() {
  return useContext(SettingsContext)?.language ?? DEFAULT_SETTINGS.language;
}

export function useSettings() {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error("useSettings must be used within SettingsProvider");
  return ctx;
}

export function SettingsProvider({ children }: { children: ReactNode }) {
  const { status, data: session } = useSession();
  const owner = sessionUserKey(session);
  const storageKey = status === "loading" ? null : settingsKey(owner);
  const legacyKey = owner ? legacySettingsKey(session?.user?.email ?? session?.user?.name) : null;
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [temporary, setTemporary] = useState<Partial<Settings> | null>(null);
  if (storageKey && storageKey !== loadedKey) {
    setLoadedKey(storageKey);
    setTemporary(null);
    setSettings(readPersistedSettings(storageKey) ?? (legacyKey ? readPersistedSettings(legacyKey) : null)
      ?? { ...DEFAULT_SETTINGS, language: inferLanguageFromNavigator() });
  }
  const current = temporary ? { ...settings, ...temporary } : settings;
  const { language, theme } = current;

  function applySettings(changes: Partial<Settings>) {
    // Merge pending edits with the latest disk values, even after the dialog
    // was closed or another tab changed a different preference.
    const patch = temporary ? { ...temporary, ...changes } : changes;
    const latest = storageKey ? readPersistedSettings(storageKey) : null;
    const next = { ...(latest ?? settings), ...patch };
    const stored = storageKey !== null && writePersistedSettings(storageKey, next, legacyKey);
    if (stored) setSettings(next);
    setTemporary(stored ? null : patch);
    return stored;
  }

  // 테마는 paint 전에 반영해 깜빡임 최소화
  useLayoutEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.uiLang = language;
  }, [language]);

  const persistInitial = useEffectEvent((key: string) => writePersistedSettings(key, settings, legacyKey));
  useEffect(() => {
    if (!storageKey) return;
    // Migrate once per account. Never write a received storage event back.
    persistInitial(storageKey);
    const sync = (event: StorageEvent) => {
      if (event.key !== storageKey && event.key !== null) return;
      setSettings(readPersistedSettings(storageKey) ?? { ...DEFAULT_SETTINGS, language: inferLanguageFromNavigator() });
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [storageKey]);

  return (
    <SettingsContext.Provider value={{ ...current, applySettings }}>
      {children}
    </SettingsContext.Provider>
  );
}
