"use client";

import { useSyncExternalStore } from "react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelName } from "@/features/arena/data/format";
import type { LeagueMatch } from "@/features/arena/data/types";
import { ArenaLink as Link, useArenaHref } from "./ArenaShell";
import { formatClock } from "./clock.mjs";
import MatchBoard from "./MatchBoard";
import catalog from "./catalog.module.css";
import styles from "./league/league.module.css";

type Side = "white" | "black";
export type CardClock = { white: number; black: number; active: Side | null };

const motionQuery = "(prefers-reduced-motion: reduce)";
const subscribeMotion = (change: () => void) => {
  const media = window.matchMedia(motionQuery);
  media.addEventListener("change", change);
  return () => media.removeEventListener("change", change);
};
export function useReducedMotion() {
  return useSyncExternalStore(subscribeMotion, () => window.matchMedia(motionQuery).matches, () => true);
}

function statusLabel(match: LeagueMatch) {
  if (match.status === "running") return "LIVE";
  if (match.status === "queued") return "대기 중";
  if (match.status === "completed") return match.result === "1/2-1/2" ? "½ – ½" : match.result?.replace("-", " – ");
  return match.status === "limit" ? "호출 한도" : "중단";
}

export default function MatchCard({ match, reducedMotion, clock, note }: {
  match: LeagueMatch; reducedMotion: boolean; clock?: CardClock | null; note?: string;
}) {
  const href = useArenaHref();
  const live = match.status === "running";
  const player = (side: Side) => <span className={styles.player}><ModelIcon model={match[side]} size={16} /><span>{modelName(match[side])}</span>
    {clock && <time className={styles.clock} data-active={live && clock.active === side}>{formatClock(clock[side])}</time>}</span>;
  return <Link href={href(`/live?match=${encodeURIComponent(match.id)}`)} className={`${styles.card} ${live ? catalog.live : ""}`}
    aria-label={`${modelName(match.white)} 대 ${modelName(match.black)}, ${statusLabel(match)}, 관전하기`}>
    {player("black")}
    <div className={styles.board} aria-hidden="true">
      <MatchBoard id={`card-${match.id}`} fen={match.fen} lastMove={match.last_move ?? undefined} live={live} reducedMotion={reducedMotion} />
    </div>
    {player("white")}
    <span className={catalog.matchMeta}><span className={live ? catalog.liveLabel : catalog.accent}>{statusLabel(match)}</span>{Math.ceil(match.ply / 2)}수</span>
    {(note || match.opening) && <span className={styles.opening}>{[note, match.opening].filter(Boolean).join(" · ")}</span>}
  </Link>;
}
