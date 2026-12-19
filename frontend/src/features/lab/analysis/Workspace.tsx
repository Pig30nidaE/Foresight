import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Chess } from "chess.js";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { PracticeBoard } from "../PracticeBoard";
import { fromFen, play, threefold, type Analysis } from "./game";
import EnginePanel from "./EnginePanel";
import Notation from "./Notation";
import Glyph from "./Glyph";
import SaveStudy from "./SaveStudy";
import ImportDialog from "./ImportDialog";
import ShareDialog from "./ShareDialog";
import EditMove from "./EditMove";
import styles from "./analysis.module.css";

type Modal = "import" | "share" | "save" | "edit";

export default function Workspace({ initial }: { initial: Analysis | null }) {
  const ko = useSettings().language === "ko";
  const [game, setGame] = useState(() => initial ?? fromFen());
  const [modal, setModal] = useState<Modal>();
  const [black, setBlack] = useState(false);
  const [error, setError] = useState<"input" | "move" | null>(initial ? null : "input");
  const { headers, line, ply } = game;
  const current = line[ply];
  const board = useMemo(() => new Chess(current.fen), [current.fen]);
  const players = headers.White && headers.Black && headers.White !== "?" && headers.Black !== "?" ? `${headers.White} – ${headers.Black}` : "";
  const title = game.title || headers.Opening || players || (ko ? "분석 보드" : "Analysis board");
  const end = board.isCheckmate() ? (ko ? "체크메이트" : "Checkmate")
    : board.isStalemate() ? (ko ? "스테일메이트" : "Stalemate")
    : threefold(game) ? (ko ? "3회 동형 반복" : "Threefold repetition")
    : board.isDraw() ? (ko ? "무승부" : "Draw") : "";
  const status = end || (board.turn() === "w" ? (ko ? "백 차례" : "White to move") : (ko ? "흑 차례" : "Black to move"));
  const flip = ko ? "체스판 뒤집기" : "Flip board";
  const load = ko ? "가져오기" : "Import";
  const share = ko ? "국면 공유" : "Share position";
  const my = ko ? "내 연구" : "My studies";
  const save = ko ? "연구 저장" : "Save study";
  const close = () => setModal(undefined);

  function change(next: Analysis) {
    setGame(next);
    setError(null);
    close();
  }

  function apply(moves: string[]) {
    try {
      change(play(game, moves));
      return true;
    } catch {
      setError("move");
      return false;
    }
  }

  useEffect(() => {
    if (modal) return;
    function navigate(event: KeyboardEvent) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || document.querySelector("dialog[open]")) return;
      if (event.target instanceof HTMLElement && (event.target.isContentEditable || event.target.closest("input, textarea, select"))) return;
      const next = { ArrowLeft: ply - 1, ArrowRight: ply + 1, Home: 0, End: line.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      if (next >= 0 && next < line.length) setGame(previous => ({ ...previous, ply: next }));
    }
    window.addEventListener("keydown", navigate);
    return () => window.removeEventListener("keydown", navigate);
  }, [ply, line.length, modal]);

  return <>
    {error && <p className={styles.error} role="alert">{error === "input"
      ? (ko ? "기보나 국면이 올바르지 않습니다. 가져오기에서 PGN 또는 FEN을 확인해 주세요." : "Invalid game or position. Check the PGN or FEN in Import.")
      : (ko ? "이 수순을 추가할 수 없습니다." : "Cannot add this continuation.")}</p>}
    <div className={styles.workspace}>
      <section>
        <div className={styles.heading}>
          <h1 title={title}>{title}</h1>
          <button aria-label={flip} title={flip} aria-pressed={black} onClick={() => setBlack(!black)}><span aria-live="polite">{status}</span></button>
        </div>
        <PracticeBoard fen={current.fen} last={current.move} black={black} onMove={end ? undefined : move => apply([move.san])} />
        <div className={styles.controls}>
          <button type="button" title={load} aria-label={load} onClick={() => setModal("import")}><Glyph name="import" /></button>
          <button type="button" title={share} aria-label={share} onClick={() => setModal("share")}><Glyph name="share" /></button>
          <Link title={my} aria-label={my} href="/mypage?tab=studies"><Glyph name="folder" /></Link>
          <button type="button" title={save} aria-label={save} onClick={() => setModal("save")}><Glyph name="bookmark" /></button>
        </div>
      </section>
      <div className={styles.panel}>
        <EnginePanel game={game} title={title} end={end} onPlay={apply} />
        <Notation game={game} title={title} onChange={change} onEdit={() => setModal("edit")} />
      </div>
    </div>
    {modal === "import" && <ImportDialog game={game} onClose={close} onChange={change} />}
    {modal === "share" && <ShareDialog game={game} title={title} status={status} players={players} onClose={close} />}
    {modal === "edit" && <EditMove game={game} onClose={close} onChange={change} />}
    {modal === "save" && <SaveStudy game={game} title={title} onClose={close} />}
  </>;
}
