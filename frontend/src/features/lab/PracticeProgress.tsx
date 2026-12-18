"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useSession } from "next-auth/react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";

export type Attempt = {
  id: string;
  at: number;
  result: "solved" | "assisted" | "miss" | "revealed";
};
export type TimedRun = { deadline: number; ids: string[]; cursor: number; score: number; lastResult?: Attempt["result"] };
export type LessonProgress = { step: number; done: number[] };
export type Progress = {
  lastLesson: number;
  lessons: Record<number, LessonProgress>;
  attempts: Attempt[];
  custom: Record<string, { fen: string; solution: string }>;
  best: number;
  timed?: TimedRun;
};

const initial: Progress = { lastLesson: 3, lessons: {}, attempts: [], custom: {}, best: 0 };

type Snapshot = { raw: string | null; progress: Progress };
const empty: Snapshot = { raw: null, progress: initial };

function load(key: string, previous: Snapshot): Snapshot {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === previous.raw) return previous;
    return raw ? { raw, progress: { ...initial, ...JSON.parse(raw) } } : empty;
  } catch {
    return previous;
  }
}

type Store = {
  progress: Progress;
  save: (update: (current: Progress) => Progress) => void;
  scope: string;
  signedIn: boolean;
};
const Context = createContext<Store | null>(null);

function ScopedProgress({ children, scope }: { children: ReactNode; scope: string }) {
  const key = `foresight.lab.v1.${encodeURIComponent(scope)}`;
  const [snapshot, setSnapshot] = useState(() => load(key, empty));
  const current = useRef(snapshot);

  useEffect(() => {
    function sync(event?: StorageEvent) {
      if (event && event.key !== key && event.key !== null) return;
      current.current = load(key, current.current);
      setSnapshot(current.current);
    }
    sync();
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [key]);

  const save = useCallback<Store["save"]>((update) => {
    // The other tab's storage event may still be queued when this move lands.
    const latest = load(key, current.current);
    const next = update(latest.progress);
    let updated = latest;
    if (next !== latest.progress) {
      let raw = latest.raw;
      try {
        const encoded = JSON.stringify(next);
        window.localStorage.setItem(key, encoded);
        raw = encoded;
      } catch {
        // Keep this session usable even when the browser cannot persist progress.
      }
      updated = { raw, progress: next };
    }
    current.current = updated;
    setSnapshot(updated);
  }, [key]);
  return <Context.Provider value={{ progress: snapshot.progress, save, scope, signedIn: scope !== "guest" }}>{children}</Context.Provider>;
}

export function PracticeProgress({ children }: { children: ReactNode }) {
  const { data: session, status } = useSession();
  const { language } = useSettings();
  if (status === "loading") return <p role="status">{language === "ko" ? "불러오는 중…" : "Loading…"}</p>;
  const scope = sessionUserKey(session) ?? "guest";
  return <ScopedProgress key={scope} scope={scope}>{children}</ScopedProgress>;
}

export function usePractice() {
  const store = useContext(Context);
  if (!store) throw new Error("Missing PracticeProgress provider");
  return store;
}
