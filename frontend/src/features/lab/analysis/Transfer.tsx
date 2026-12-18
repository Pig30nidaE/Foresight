import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { storeTransfer, transferStorageError } from "@/shared/lib/accountStorage";
import { useState, type ReactNode } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { exportPgn, pathToCursor, type Analysis } from "./game";

class OversizedStudy extends Error {}

export function studySizeHint(ko: boolean) {
  return ko ? "저장 한도를 넘었습니다. 기보의 수나 주석, 변화도를 줄여 주세요."
    : "This study is too large. Shorten the game, notes or variations.";
}

export function studyTransferError(error: unknown, ko: boolean) {
  return error instanceof OversizedStudy ? studySizeHint(ko) : transferStorageError(error, ko);
}

// Don't put private annotations, players or an arbitrarily long PGN in a URL.
// The callback and the composer are both same-tab, same-origin navigations.
function storeGame(game: Analysis, owner: string | null, destination: "resume" | "compose", title = game.title) {
  const { pgn, tooLarge } = exportPgn(game);
  if (tooLarge) throw new OversizedStudy();
  return storeTransfer(destination, owner, {
    title, fen: game.line[game.ply].fen, ply: game.ply, pgn, path: pathToCursor(game),
  });
}

export function resumeAnalysisHref(game: Analysis, owner: string | null, title = game.title) {
  return `/lab/analysis?resume=${storeGame(game, owner, "resume", title)}`;
}

export function Transfer({ game, title, action, children, className, label, disabled }: {
  game: Analysis;
  title: string;
  action: "signin" | "forum";
  children: ReactNode;
  className?: string;
  label?: string;
  disabled?: boolean;
}) {
  const router = useRouter();
  const { data, status } = useSession();
  const ko = useSettings().language === "ko";
  const [error, setError] = useState("");
  function open() {
    try {
      const owner = sessionUserKey(data);
      const href = action === "signin" ? `/auth/signin?callbackUrl=${encodeURIComponent(resumeAnalysisHref(game, owner, title))}`
        : `/forum?compose=1&lab=${storeGame(game, owner, "compose", title)}`;
      router.push(href);
    } catch (err) {
      setError(studyTransferError(err, ko));
    }
  }
  return <>
    <button type="button" className={className} title={label} aria-label={label} disabled={disabled || status === "loading"} onClick={open}>{children}</button>
    {error && <span role="alert">{error}</span>}
  </>;
}
