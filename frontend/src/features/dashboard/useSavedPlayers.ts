"use client";

import { useMemo, useState, useSyncExternalStore } from "react";
import { useSession } from "next-auth/react";
import type { Platform } from "@/shared/types";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";

export type SavedPlayer = { platform: Platform; username: string };
const changed = "foresight:saved-players";

function subscribe(listener: () => void) {
  window.addEventListener(changed, listener);
  window.addEventListener("storage", listener);
  return () => {
    window.removeEventListener(changed, listener);
    window.removeEventListener("storage", listener);
  };
}

function parse(raw: string | null): SavedPlayer[] {
  if (!raw) return [];
  try {
    const items: unknown = JSON.parse(raw);
    return Array.isArray(items) ? items.filter((item) =>
      (item?.platform === "chess.com" || item?.platform === "lichess") && typeof item.username === "string" && item.username.trim(),
    ) : [];
  } catch {
    return [];
  }
}

export function samePlayer(a: SavedPlayer, b: SavedPlayer) {
  return a.platform === b.platform && a.username.toLowerCase() === b.username.toLowerCase();
}

export function useSavedPlayers() {
  const { data, status } = useSession();
  const owner = status === "unauthenticated" ? "guest" : sessionUserKey(data);
  const key = owner && `foresight.saved-players.${encodeURIComponent(owner)}`;
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const raw = useSyncExternalStore(subscribe, () => {
    try { return key ? localStorage.getItem(key) : null; }
    catch { return null; }
  }, () => null);
  const players = useMemo(() => parse(raw), [raw]);

  function toggle({ platform, username }: SavedPlayer) {
    if (!key) return;
    const player = { platform, username };
    try {
      const current = parse(localStorage.getItem(key));
      const next = current.filter((entry) => !samePlayer(entry, player));
      if (next.length === current.length) next.unshift(player);
      localStorage.setItem(key, JSON.stringify(next));
      setFailedKey(null);
      window.dispatchEvent(new Event(changed));
    } catch {
      setFailedKey(key);
    }
  }

  return { players, toggle, ready: !!key, error: !!key && failedKey === key };
}
