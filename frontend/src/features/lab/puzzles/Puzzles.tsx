"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { getMyAnalysisReport } from "@/features/user-profile/api";
import type { ReportDrill } from "@/features/user-profile/types";
import { PracticeProgress, usePractice } from "../PracticeProgress";
import { LabIcon } from "../LabIcon";
import { drillId } from "@/features/user-profile/drillId";
import { byId, daily, fromInput, labels, shuffledDeck, type Mode, type Puzzle } from "./catalog";
import { missed, noDrills, type Drills } from "./history";
import PuzzleHome from "./PuzzleHome";
import { PuzzleHistory, PuzzleInput } from "./PuzzleTools";
import { PuzzleRound, TimeAttack } from "./PuzzleRound";
import styles from "./puzzles.module.css";
import common from "../practice.module.css";

function Notice({ message, action, href, retry }: { message: string; action?: string; href?: string; retry?: () => void }) {
  const { language } = useSettings();
  return <section className={styles.notice}>
    <p role="status">{message}</p>
    {action && (retry ? <button className={common.action} onClick={retry}>{action}</button> : <Link className={common.action} href={href!}>{action}</Link>)}
    <Link href="/lab/puzzles"><LabIcon name="back" />{language === "ko" ? "퍼즐 홈" : "Puzzle home"}</Link>
  </section>;
}

function Session({ mode, drills, input }: { mode: Mode; drills: Drills; input: Puzzle | null }) {
  const params = useSearchParams();
  const { progress } = usePractice();
  const { language } = useSettings();
  const ko = language === "ko";
  // Keep this run fixed while new attempts change the review queue.
  const [ids] = useState(() => {
    switch (mode) {
      case "mine": {
        const id = params.get("id");
        return id === null ? Array.from(drills.keys()) : drills.has(id) ? [id] : [];
      }
      case "review": return missed(progress.attempts, drills);
      case "daily": return [daily(new Date()).id];
      case "custom": return input ? [input.id] : [];
      case "lesson": return [`lesson:${params.get("id")}`];
      case "history": return [params.get("id") ?? ""];
      default: {
        const deck = shuffledDeck(params.get("theme"), Number(params.get("level")));
        const first = deck.indexOf(params.get("first") ?? "");
        if (first > 0) [deck[0], deck[first]] = [deck[first], deck[0]];
        return deck;
      }
    }
  });
  const [index, setIndex] = useState(0);
  const id = ids[index] ?? "";
  const { custom } = progress;
  const puzzle = useMemo(() => input ?? byId(id, drills, { custom }), [input, id, drills, custom]);
  if (!puzzle) return <Notice message={ko ? "연습할 수 있는 퍼즐이 없습니다." : "No puzzles are available in this set."} />;
  function advance() {
    setIndex(index + 1);
    window.scrollTo(0, 0);
  }
  return <PuzzleRound key={puzzle.id} puzzle={puzzle} mode={mode} count={ids.length} index={index} onNext={index + 1 < ids.length ? advance : undefined} />;
}

function indexDrills(drills: ReportDrill[]): Drills {
  const index = new Map<string, ReportDrill>();
  for (const drill of drills) index.set(drillId(drill), drill);
  return index;
}

function PracticeRoutes() {
  const params = useSearchParams();
  const { language } = useSettings();
  const { scope, signedIn, progress } = usePractice();
  const ko = language === "ko";
  const selected = params.get("mode");
  const hasInput = params.has("fen") || params.has("solution");
  const mode: Mode | null = hasInput ? "custom" : selected && Object.hasOwn(labels, selected) ? selected as Mode : null;
  const source = params.get("platform");
  const platform = mode === "mine" && (source === "chess.com" || source === "lichess") ? source : undefined;
  const id = params.get("id");
  const needsDrills = signedIn && (
    !mode || mode === "mine" ||
    (mode === "history" && id ? id.startsWith("mine:") :
      (mode === "review" || mode === "history") && progress.attempts.some(attempt => attempt.id.startsWith("mine:")))
  );
  const query = useQuery({
    queryKey: ["lab-drills", scope, platform],
    enabled: needsDrills,
    select: indexDrills,
    gcTime: 0, retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      const token = await getBackendJwt();
      if (!token) throw new Error("Sign in required");
      return (await getMyAnalysisReport(token, platform, signal)).drills;
    },
  });
  const input = useMemo(() => hasInput ? fromInput(params.get("fen") ?? "", params.get("solution") ?? "", params.get("before"), params.get("last")) : null, [hasInput, params]);
  const drills = query.data ?? noDrills;
  if (!mode) return <PuzzleHome drills={drills} drillStatus={signedIn ? query.status : "guest"} />;
  if (mode === "custom" && !input) return <PuzzleInput key={params.toString()} invalid={hasInput} />;
  if (mode === "timed") return <TimeAttack />;
  if (mode === "mine" && !signedIn) {
    const callbackUrl = `/lab/puzzles?${params}`;
    return <Notice message={ko ? "로그인하면 연결한 계정의 경기에서 놓친 수를 연습할 수 있습니다." : "Sign in to practice missed moves from your linked games."}
      action={ko ? "로그인" : "Sign in"} href={`/auth/signin?callbackUrl=${encodeURIComponent(callbackUrl)}`} />;
  }
  if (needsDrills && query.isPending) {
    return <p className={styles.notice} role="status">{ko ? "연습 국면을 불러오는 중…" : "Loading practice positions…"}</p>;
  }
  if (mode === "mine") {
    if (query.isError) return <Notice message={ko ? "내 경기에서 연습 국면을 불러오지 못했습니다." : "Could not load practice positions from your games."}
      action={ko ? "다시 시도" : "Retry"} retry={() => void query.refetch()} />;
    if (!drills.size) return <Notice message={ko ? "최근 30일 동안 연결한 계정으로 복기한 경기에서 놓친 수가 없습니다." : "No missed moves in your linked game reviews from the past 30 days."}
      action={ko ? "내 리포트 보기" : "View my report"} href="/mypage?tab=report" />;
  }
  if (mode === "history" && !params.has("id")) return <PuzzleHistory drills={drills} />;
  return <Session key={params.toString()} mode={mode} drills={drills} input={input} />;
}

export default function Puzzles() {
  return <PracticeProgress><PracticeRoutes /></PracticeProgress>;
}
