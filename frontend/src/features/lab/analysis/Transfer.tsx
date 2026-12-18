import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { storeTransfer } from "@/shared/lib/accountStorage";
import { useState, type ReactNode } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { exportPgn, pathToCursor, type Analysis } from "./game";

// Don't put private annotations, players or an arbitrarily long PGN in a URL.
// The callback and the composer are both same-tab, same-origin navigations.
function storeGame(game: Analysis, owner: string | null, destination: "resume" | "compose", title = game.title) {
  return storeTransfer(destination, owner, {
    title, fen: game.line[game.ply].fen, ply: game.ply, pgn: exportPgn(game).pgn, path: pathToCursor(game),
  });
}

export function resumeAnalysisHref(game: Analysis, owner: string | null, title = game.title) {
  return `/lab/analysis?resume=${storeGame(game, owner, "resume", title)}`;
}

export function Transfer({ game, title, action, children, className, label }: {
  game: Analysis;
  title: string;
  action: "signin" | "forum";
  children: ReactNode;
  className?: string;
  label?: string;
}) {
  const router = useRouter();
  const { data, status } = useSession();
  const ko = useSettings().language === "ko";
  const [failed, setFailed] = useState(false);
  function open() {
    try {
      const owner = sessionUserKey(data);
      const href = action === "signin" ? `/auth/signin?callbackUrl=${encodeURIComponent(resumeAnalysisHref(game, owner, title))}`
        : `/forum?compose=1&lab=${storeGame(game, owner, "compose", title)}`;
      router.push(href);
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      setFailed(true);
    }
  }
  return <>
    <button type="button" className={className} title={label} aria-label={label} disabled={status === "loading"} onClick={open}>{children}</button>
    {failed && <span role="alert">{ko ? "브라우저 저장소를 허용해 주세요." : "Please allow browser storage."}</span>}
  </>;
}
