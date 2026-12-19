import Link from "next/link";
import { useState } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { exportPgn, moveLabel, positionPgn, type Analysis } from "./game";
import Dialog from "./Dialog";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

export default function ShareDialog({ game, title, status, players, onClose }: {
  game: Analysis;
  title: string;
  status: string;
  players: string;
  onClose: () => void;
}) {
  const ko = useSettings().language === "ko";
  const [message, setMessage] = useState("");
  const [manual, setManual] = useState("");
  const current = game.line[game.ply];
  const { move, fen } = current;
  const pgn = positionPgn(game);
  const params = game.ply ? new URLSearchParams({ pgn, ply: String(game.ply) }) : new URLSearchParams({ fen });
  const link = `/lab/analysis?${params}`;
  const question = ko ? "게시판에 질문하기" : "Ask on the board";
  const linkLabel = ko ? "링크 복사" : "Copy link";

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setMessage(ko ? "복사했습니다." : "Copied.");
      setManual("");
    } catch {
      setMessage(ko ? "아래 내용을 직접 복사해 주세요." : "Select and copy the text below.");
      setManual(text);
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([exportPgn(game).pgn], { type: "application/x-chess-pgn;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "foresight.pgn";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <Dialog kind="share" title={ko ? "국면 공유" : "Share position"} onClose={onClose}>
    <div className={styles.preview}>
      <div className={styles.diagram}><PositionThumbnail fen={fen} lastMove={move} /></div>
      <div className={styles.meta}>
        <h3>{title}</h3>
        <p>{move && `${moveLabel(move)}　/　`}{status}</p>
        {players && <span>{players}</span>}
        <small>{ko ? "선택한 수까지 기보를 첨부합니다." : "The link includes moves through this position."}</small>
      </div>
    </div>
    <div className={styles.actions}>
      <button type="button" title={linkLabel} aria-label={linkLabel} onClick={() => copy(new URL(link, window.location.origin).href)}><Glyph name="copy" /></button>
      <button type="button" className={styles.text} onClick={() => copy(fen)}>{ko ? "FEN 복사" : "Copy FEN"}</button>
      <button type="button" className={styles.text} onClick={download}>{ko ? "전체 PGN 저장" : "Download PGN"}</button>
      <Link title={question} aria-label={question} className={styles.primary} href={`/board?${new URLSearchParams({ compose: "1", fen, pgn, ply: String(game.ply) })}`}>
        <Glyph name="question" />
      </Link>
    </div>
    {message && <p className={styles.detail} role="status">{message}</p>}
    {manual && <textarea value={manual} readOnly onFocus={event => event.target.select()} aria-label={message} />}
  </Dialog>;
}
