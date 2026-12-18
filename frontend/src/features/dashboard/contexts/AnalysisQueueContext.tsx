"use client";

import { createContext, useCallback, useContext, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { saveMyAnalyzedGame } from "@/features/user-profile/api";
import { streamGameAnalysis } from "@/shared/lib/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { clearTransfers, settingsKey } from "@/shared/lib/accountStorage";
import type { AnalyzedMove, AnalysisSSEEvent, BothPlayersAnalysis, Platform, ReviewPhase } from "@/shared/types";

export type QueueItemStatus = "queued" | "analyzing" | "complete" | "error";

export interface QueueItem {
  id: string;
  platform: Platform;
  gameId: string;
  pgn: string;
  depth: number;
  label: string;
  dashboardHref?: string;
  reviewProof?: string | null;
  status: QueueItemStatus;
  phase: ReviewPhase | null;
  progress: number;
  totalMoves: number;
  result: BothPlayersAnalysis | null;
  error: string | null;
}

type CompletedReview = Pick<QueueItem, "id" | "platform" | "gameId" | "pgn" | "depth" | "label" | "dashboardHref" | "result">;
const CACHE_PREFIX = "foresight.review.v21";
const CACHE_LIMIT = 8;
const REVIEW_QUERIES: Record<string, true> = {
  "my-profile": true, "analyzed-games": true, "reviewed-games": true, "saved-game": true,
  "analysis-report": true, "brilliant-cards": true, "visitor-profile": true, "lab-drills": true,
};

function reviewId(platform: Platform, gameId: string, depth: number): string {
  return JSON.stringify([platform, gameId, depth]);
}

type ResultEvent = Extract<AnalysisSSEEvent, { type: "preview_complete" | "complete" }>;

function buildResult(moves: Map<number, AnalyzedMove>, event: ResultEvent, total: number): BothPlayersAnalysis {
  if (moves.size !== total || event.white.total_moves + event.black.total_moves !== total) {
    throw new Error("Incomplete game review");
  }
  const ordered = Array.from(moves.values()).sort((a, b) => a.halfmove - b.halfmove);
  const white = ordered.filter((m) => m.color === "white");
  const black = ordered.filter((m) => m.color === "black");
  if (white.length !== event.white.total_moves || black.length !== event.black.total_moves) {
    throw new Error("Incomplete player review");
  }
  return {
    game_id: event.game_id,
    depth: event.depth,
    phase: event.type === "preview_complete" ? "preview" : "refining",
    engine: event.engine,
    wdl_model: event.wdl_model,
    policy_version: event.policy_version,
    nodes_budget: event.nodes_budget,
    white_player: event.white.username,
    black_player: event.black.username,
    white_analysis: { ...event.white, analyzed_moves: white },
    black_analysis: { ...event.black, analyzed_moves: black },
    opening: event.opening,
  };
}

class AnalysisQueueStore {
  private items: QueueItem[] = [];
  private completed = new Map<string, QueueItem>();
  private listeners = new Set<() => void>();
  private active: { id: string; controller: AbortController } | null = null;

  constructor(private readonly storageKey: string, private readonly client: QueryClient) {
    if (typeof window === "undefined") return;
    this.loadCompleted();
  }

  private loadCompleted() {
    try {
      const raw = window.localStorage.getItem(this.storageKey);
      const entries: CompletedReview[] = raw ? JSON.parse(raw) : [];
      this.completed.clear();
      for (const entry of entries) {
        if (!entry.result || entry.result.phase !== "refining" || entry.result.depth !== entry.depth) continue;
        if (entry.id !== reviewId(entry.platform, entry.gameId, entry.depth)) continue;
        const totalMoves = entry.result.white_analysis.total_moves + entry.result.black_analysis.total_moves;
        this.completed.set(entry.id, { ...entry, status: "complete", phase: "refining", totalMoves, progress: totalMoves, error: null });
      }
    } catch {
      // A malformed or unavailable browser cache must not block analysis.
    }
  }

  // Cache eviction is not deletion. Signal explicit removals separately, even
  // for legacy bookmarks or games outside the eight cached results.
  private removals: BroadcastChannel | null = null;

  private syncCompleted = (event: StorageEvent) => {
    if (event.key !== this.storageKey && event.key !== null) return;
    this.loadCompleted();
    // getItem() also reads from completed; publish a new snapshot for consumers.
    this.items = this.items.slice();
    this.emit();
  };

  private emit() { for (const listener of this.listeners) listener(); }

  subscribe = (listener: () => void) => {
    if (!this.listeners.size) {
      window.addEventListener("storage", this.syncCompleted);
      if (typeof BroadcastChannel !== "undefined") {
        this.removals = new BroadcastChannel(`${this.storageKey}.removed`);
        this.removals.onmessage = ({ data }: MessageEvent<string | null>) => {
          if (data) {
            this.completed.delete(data);
            this.remove(data);
          }
          this.refreshProfile();
        };
      }
    }
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
      if (!this.listeners.size) {
        window.removeEventListener("storage", this.syncCompleted);
        this.removals?.close();
        this.removals = null;
      }
    };
  };

  getSnapshot = () => this.items;

  getItem(platform: Platform, gameId: string, depth: number, pgn?: string | null): QueueItem | undefined {
    const id = reviewId(platform, gameId, depth);
    const matches = (item: QueueItem | undefined) => item && (!pgn || item.pgn === pgn);
    const current = this.items.find((item) => item.id === id);
    if (matches(current)) return current;
    const cached = this.completed.get(id);
    return matches(cached) ? cached : undefined;
  }

  private cacheCompleted(item: QueueItem) {
    this.completed.delete(item.id);
    this.completed.set(item.id, item);
    while (this.completed.size > CACHE_LIMIT) {
      const oldest = this.completed.keys().next().value;
      if (oldest === undefined) break;
      this.completed.delete(oldest);
    }
    this.persistCompleted();
  }

  private persistCompleted() {
    try {
      const entries: CompletedReview[] = Array.from(this.completed.values(), ({ id, platform, gameId, pgn, depth, label, dashboardHref, result }) =>
        ({ id, platform, gameId, pgn, depth, label, dashboardHref, result }));
      window.localStorage.setItem(this.storageKey, JSON.stringify(entries));
    } catch {
      // Keep the completed review in memory if the browser quota is exhausted.
    }
  }

  private async saveHistory(item: QueueItem) {
    const token = await getBackendJwt();
    if (!token) return;
    await saveMyAnalyzedGame(token, { game_id: item.gameId, label: item.label, depth: item.depth, dashboard_href: item.dashboardHref ?? null });
  }

  private refreshProfile() {
    void this.client.invalidateQueries({ predicate: ({ queryKey }) => Object.hasOwn(REVIEW_QUERIES, String(queryKey[0])) });
  }

  private update(id: string, patch: Partial<QueueItem>) {
    this.items = this.items.map((item) => item.id === id ? { ...item, ...patch } : item);
    this.emit();
  }

  enqueue(platform: Platform, gameId: string, pgn: string, depth: number, label: string, dashboardHref?: string, reviewProof?: string | null) {
    const id = reviewId(platform, gameId, depth);
    const existing = this.getItem(platform, gameId, depth, pgn);
    if (existing && existing.status !== "error") return;
    if (this.active?.id === id) this.active.controller.abort();
    this.items = [...this.items.filter((item) => item.id !== id), {
      id, platform, gameId, pgn, depth, label, dashboardHref, reviewProof,
      status: "queued", phase: null, progress: 0, totalMoves: 0, result: null, error: null,
    }];
    this.emit();
    void this.processNext();
  }

  remove(id: string) {
    if (this.active?.id === id) this.active.controller.abort();
    this.items = this.items.filter((item) => item.id !== id);
    this.emit();
  }

  forgetReview(platform: Platform | null, gameId: string, depth: number) {
    const id = platform && reviewId(platform, gameId, depth);
    if (id) {
      if (this.completed.delete(id)) this.persistCompleted();
      this.remove(id);
    }
    this.removals?.postMessage(id);
  }

  clearCompleted() {
    this.items = this.items.filter((item) => item.status !== "complete");
    this.emit();
  }

  abortAllAndClear() {
    this.active?.controller.abort();
    this.items = [];
    this.completed.clear();
    this.emit();
  }

  private async processNext() {
    if (this.active) return;
    const next = this.items.find((item) => item.status === "queued");
    if (!next) return;
    const controller = new AbortController();
    this.active = { id: next.id, controller };
    const moves = new Map<number, AnalyzedMove>();
    let total = 0;
    let phase: ReviewPhase | null = null;
    let phaseDepth = 0;
    try {
      for await (const event of streamGameAnalysis(
        next.pgn, next.gameId, next.depth, controller.signal, next.platform, next.reviewProof,
      )) {
        if (controller.signal.aborted) return;
        switch (event.type) {
          case "queued":
            break;
          case "init":
            total = event.total_moves;
            if (event.depth !== next.depth || total <= 0) throw new Error("Invalid review metadata");
            this.update(next.id, { totalMoves: total });
            break;
          case "phase":
            phase = event.phase;
            phaseDepth = event.depth;
            moves.clear();
            this.update(next.id, { phase, status: "analyzing", progress: 0 });
            break;
          case "move":
            if (!phase || event.data.halfmove < 0 || event.data.halfmove >= total) throw new Error("Invalid review move");
            moves.set(event.data.halfmove, event.data);
            this.update(next.id, { progress: moves.size });
            break;
          case "preview_complete":
          case "complete": {
            const final = event.type === "complete";
            if (event.game_id !== next.gameId || event.depth !== phaseDepth || phase !== (final ? "refining" : "preview") || (final && event.depth !== next.depth)) {
              throw new Error("Invalid review phase");
            }
            const result = buildResult(moves, event, total);
            if (!final) {
              this.update(next.id, { result });
              break;
            }
            const completed: QueueItem = { ...next, result, phase, status: "complete", progress: total, totalMoves: total, error: null };
            this.cacheCompleted(completed);
            this.update(next.id, completed);
            // Provider-backed reviews are already persisted atomically before `complete`.
            if (next.reviewProof) this.refreshProfile();
            else void this.saveHistory(completed).then(() => this.refreshProfile()).catch(() => {
              // An offline history write must not discard a completed local review.
            });
            return;
          }
          case "error":
            throw new Error(event.message);
        }
      }
      if (!controller.signal.aborted) throw new Error("Review connection closed before completion");
    } catch (error) {
      if (!controller.signal.aborted) this.update(next.id, { status: "error", error: error instanceof Error ? error.message : String(error) });
    } finally {
      this.active = null;
      void this.processNext();
    }
  }
}

const stores = new Map<string, AnalysisQueueStore>();
function getOrCreateStore(userKey: string, client: QueryClient): AnalysisQueueStore {
  let store = stores.get(userKey);
  if (!store) {
    store = new AnalysisQueueStore(`${CACHE_PREFIX}.${encodeURIComponent(userKey)}`, client);
    stores.set(userKey, store);
  }
  return store;
}

export function disposeAnalysisQueueForUserKey(userKey: string, options?: { forget: boolean }) {
  stores.get(userKey)?.abortAllAndClear();
  stores.delete(userKey);
  if (typeof window === "undefined") return;
  clearTransfers(userKey);
  if (!options?.forget) return;
  // Remove only this account's local data on withdrawal.
  try {
    const owner = encodeURIComponent(userKey);
    const storage = window.localStorage;
    storage.removeItem(settingsKey(userKey));
    storage.removeItem(`foresight.saved-players.${owner}`);
    storage.removeItem(`foresight.lab.v1.${owner}`);
    for (let index = storage.length - 1; index >= 0; index--) {
      const key = storage.key(index);
      if (key && /^foresight\.review\.v\d+\.(.+)$/.exec(key)?.[1] === owner) storage.removeItem(key);
    }
  } catch {
    // Storage may be disabled. Don't interrupt the sign-out after withdrawal.
  }
}

const EMPTY_ITEMS: QueueItem[] = [];
const subscribeNothing = () => () => {};
const getEmptyItems = () => EMPTY_ITEMS;

interface AnalysisQueueContextValue {
  items: QueueItem[];
  enqueue: AnalysisQueueStore["enqueue"];
  remove: (id: string) => void;
  forgetReview: AnalysisQueueStore["forgetReview"];
  clearCompleted: () => void;
  getItem: (platform: Platform, gameId: string, depth: number, pgn?: string | null) => QueueItem | undefined;
}
const AnalysisQueueContext = createContext<AnalysisQueueContextValue | null>(null);

export function AnalysisQueueProvider({ children, userKey }: { children: ReactNode; userKey: string | null }) {
  const client = useQueryClient();
  const store = userKey ? getOrCreateStore(userKey, client) : null;
  const items = useSyncExternalStore(store ? store.subscribe : subscribeNothing, store ? store.getSnapshot : getEmptyItems, getEmptyItems);
  const enqueue = useCallback<AnalysisQueueContextValue["enqueue"]>((...args) => store?.enqueue(...args), [store]);
  const remove = useCallback((id: string) => store?.remove(id), [store]);
  const clearCompleted = useCallback(() => store?.clearCompleted(), [store]);
  const getItem: AnalysisQueueContextValue["getItem"] = (...args) => store?.getItem(...args);
  const forgetReview = useCallback<AnalysisQueueContextValue["forgetReview"]>((...args) => store?.forgetReview(...args), [store]);
  return <AnalysisQueueContext.Provider value={{ items, enqueue, remove, forgetReview, clearCompleted, getItem }}>{children}</AnalysisQueueContext.Provider>;
}

export function useAnalysisQueue() {
  const ctx = useContext(AnalysisQueueContext);
  if (!ctx) throw new Error("useAnalysisQueue must be used within AnalysisQueueProvider");
  return ctx;
}
