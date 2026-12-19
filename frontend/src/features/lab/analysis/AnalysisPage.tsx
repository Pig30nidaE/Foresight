"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { loadTransfer } from "@/shared/lib/accountStorage";
import { getMyAnalyzedGame } from "@/features/user-profile/api";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { getMyStudy } from "./studies";
import { fromFen, fromPgn, TRAP, type Analysis } from "./game";
import Workspace from "./Workspace";
import styles from "./analysis.module.css";

function readPly(params: URLSearchParams) {
  const value = params.get("ply");
  if (value === null) return undefined;
  if (!/^\d+$/.test(value)) throw Error("Invalid ply");
  return Number(value);
}

function publicBoard(params: URLSearchParams) {
  try {
    if (params.has("pgn")) return fromPgn(params.get("pgn")!, readPly(params));
    if (params.has("fen")) return fromFen(params.get("fen")!);
    return fromPgn(TRAP, 10);
  } catch {
    return null;
  }
}

async function loadPrivate(params: URLSearchParams, owner: string | null, signal: AbortSignal): Promise<Analysis> {
  const study = params.get("study");
  const review = params.get("review");
  if (study || review) {
    const token = await getBackendJwt();
    if (!token) throw Error("Sign-in required");
    if (study) {
      const saved = await getMyStudy(token, study, signal);
      return {
        ...fromPgn(saved.pgn, readPly(params) ?? saved.ply, saved.path),
        title: saved.title, study: { id: study, updated_at: saved.updated_at },
      };
    }
    const saved = await getMyAnalyzedGame(token, review!, signal);
    if (!saved.pgn) throw Error("No PGN for this game");
    return { ...fromPgn(saved.pgn, readPly(params)), title: saved.label };
  }
  const saved = loadTransfer("resume", owner, params.get("resume") ?? "");
  if (!saved) throw Error("Missing session");
  const { pgn, path, ply, title } = JSON.parse(saved);
  return { ...fromPgn(pgn, ply, path), title };
}

function PrivateBoard({ params }: { params: URLSearchParams }) {
  const { status, data } = useSession();
  const ko = useSettings().language === "ko";
  const owner = sessionUserKey(data);
  const result = useQuery({
    queryKey: ["lab-board", owner, params.toString()], enabled: status === "authenticated",
    queryFn: ({ signal }) => loadPrivate(params, owner, signal), gcTime: 0, staleTime: Infinity, retry: false,
  });
  if (status === "unauthenticated") return <div className={styles.message}>
    <Link href={`/auth/signin?callbackUrl=${encodeURIComponent(`/lab/analysis?${params}`)}`}>
      {ko ? "로그인하고 내 기보 열기" : "Sign in to open your game"}
    </Link>
  </div>;
  if (result.isError) return <div className={styles.message} role="alert">
    <p>{ko ? "내 연구 또는 기보를 열 수 없습니다." : "Could not open your study or game."}</p>
    <button onClick={() => result.refetch()}>{ko ? "다시 시도" : "Try again"}</button>
    <Link href="/mypage?tab=studies">{ko ? "내 연구" : "My studies"}</Link>
  </div>;
  if (result.isPending || status !== "authenticated") return <p role="status" className={styles.message}>{ko ? "불러오는 중…" : "Loading…"}</p>;
  return <Workspace initial={result.data} />;
}

function PublicBoard({ params }: { params: URLSearchParams }) {
  const [initial] = useState(() => publicBoard(params));
  return <Workspace initial={initial} />;
}

export default function AnalysisPage() {
  const params = useSearchParams();
  const Screen = params.has("study") || params.has("review") || params.has("resume") ? PrivateBoard : PublicBoard;
  return <Screen key={params.toString()} params={params} />;
}
