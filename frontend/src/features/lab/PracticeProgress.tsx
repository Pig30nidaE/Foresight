"use client";

import { createContext, useContext, useRef, useState, type ReactNode } from "react";
import { useSession } from "next-auth/react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";

export type Attempt = {
  id: string;
  at: number;
  result: "solved" | "assisted" | "miss" | "revealed";
};
export type TimedRun = { deadline: number; ids: string[]; cursor: number; score: number };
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

function load(key: string): Progress {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw) return { ...initial, ...JSON.parse(raw) };
  } catch {
    // Private browsing can make local storage unavailable.
  }
  return initial;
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
  const [progress, setProgress] = useState(() => load(key));
  const current = useRef(progress);
  function save(update: (state: Progress) => Progress) {
    const next = update(current.current);
    current.current = next;
    setProgress(next);
    try {
      window.localStorage.setItem(key, JSON.stringify(next));
    } catch {
      // Keep this session usable even when the browser cannot persist progress.
    }
  }
  return <Context.Provider value={{ progress, save, scope, signedIn: scope !== "guest" }}>{children}</Context.Provider>;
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
