import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import api from "@/shared/lib/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { Transfer } from "./Transfer";
import type { Analysis } from "./game";
import styles from "./analysis.module.css";

type Variation = { cp: number | null; mate: number | null; moves: string[] };
type Result = { engine: string; depth: number; lines: Variation[] };

function label({ mate, cp }: Variation) {
  if (mate !== null) return `${mate < 0 ? "−" : ""}M${Math.abs(mate)}`;
  const points = (cp ?? 0) / 100;
  return `${points < 0 ? "−" : points > 0 ? "+" : ""}${Math.abs(points).toFixed(2)}`;
}

async function evaluate(fen: string, signal: AbortSignal) {
  // Scrubbing through the notation should never enqueue a game review per ply.
  const { promise, resolve, reject } = Promise.withResolvers<void>();
  const timer = setTimeout(resolve, 200);
  const cancel = () => { clearTimeout(timer); reject(signal.reason); };
  signal.addEventListener("abort", cancel, { once: true });
  await promise;
  signal.removeEventListener("abort", cancel);
  const token = await getBackendJwt();
  if (!token) throw Error("Sign-in required");
  const { data } = await api.post<Result>("/engine/position", { fen }, { signal, headers: { Authorization: `Bearer ${token}` } });
  return data;
}

export default function EnginePanel({ game, title, end, onPlay }: {
  game: Analysis;
  title: string;
  end: string;
  onPlay: (moves: string[]) => boolean;
}) {
  const { status, data: session } = useSession();
  const ko = useSettings().language === "ko";
  const fen = game.line[game.ply].fen;
  const search = useQuery({
    queryKey: ["lab-position", sessionUserKey(session), fen], queryFn: ({ signal }) => evaluate(fen, signal),
    enabled: status === "authenticated" && !end, placeholderData: keepPreviousData,
    staleTime: 5 * 60_000, gcTime: 5 * 60_000, retry: false, refetchOnWindowFocus: false,
  });
  const result = status === "authenticated" && !end ? search.data : undefined;
  const pending = !end && (status === "loading" || search.isFetching);
  return <section aria-label="Stockfish">
    <div className={styles.heading}>
      <h2>{result?.engine || "Stockfish"}</h2>
      <span role="status">{pending ? (ko ? "분석 중…" : "Analysing…") : result && `${ko ? "깊이" : "Depth"} ${result.depth}`}</span>
    </div>
    <div className={styles.lines} aria-busy={pending}>
      {end ? <p>{end}</p> : status === "unauthenticated" ? <Transfer action="signin" game={game} title={title}>
        {ko ? "로그인하고 엔진 수순 보기" : "Sign in for Stockfish variations"}
      </Transfer> : search.isError ? <button onClick={() => search.refetch()}>
        {ko ? "엔진을 연결할 수 없습니다 · 다시 시도" : "Stockfish unavailable · Retry"}
      </button> : result ? result.lines.map(line => <button key={line.moves[0]} className={styles.pv}
        title={line.moves.join(" ")} disabled={search.isPlaceholderData} onClick={() => onPlay(line.moves)}>
        <b>{label(line)}</b><span>{line.moves.slice(0, 4).join("   ")}</span>
      </button>) : <p>{ko ? "엔진 연결 중…" : "Connecting to Stockfish…"}</p>}
    </div>
  </section>;
}
