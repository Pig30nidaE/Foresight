"use client";

import { useState } from "react";
import { Copy, Download, ExternalLink } from "lucide-react";
import { modelName } from "@/features/arena/data/format";
import type { Match } from "@/features/arena/data/types";
import { chessComUrl, lichessUrl, matchPgn } from "./pgn.mjs";
import styles from "./match-export.module.css";

export default function MatchExport({ match: source, fen }: { match: Match; fen: string }) {
  const match = { ...source, white: modelName(source.white), black: modelName(source.black) };
  const [notice, setNotice] = useState("");

  async function copy() {
    try {
      await navigator.clipboard.writeText(matchPgn(match));
      setNotice("PGN을 복사했습니다.");
    } catch { setNotice("복사하지 못했습니다. PGN 저장을 이용해 주세요."); }
  }
  function save() {
    const url = URL.createObjectURL(new Blob([matchPgn(match)], { type: "application/x-chess-pgn" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${match.white}-vs-${match.black}-${match.id.slice(0, 8)}.pgn`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className={styles.export} role="group" aria-label="기보 내보내기">
    <button type="button" onClick={() => void copy()}><Copy size={13} aria-hidden="true" />PGN 복사</button>
    <button type="button" onClick={save}><Download size={13} aria-hidden="true" />PGN 저장</button>
    <a href={chessComUrl(fen)} target="_blank" rel="noopener noreferrer" title="지금 보는 국면을 chess.com에서 분석">chess.com<ExternalLink size={12} aria-hidden="true" /></a>
    <a href={lichessUrl(fen)} target="_blank" rel="noopener noreferrer" title="지금 보는 국면을 리체스에서 분석">리체스<ExternalLink size={12} aria-hidden="true" /></a>
    <span role="status" className={styles.notice}>{notice}</span>
  </div>;
}
