"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { MessageSquare, SkipForward, TextSearch } from "lucide-react";
import type { Attempt, Branch } from "./analysis-replay.mjs";
import styles from "./variation-board.module.css";

type Props = {
  model: string;
  record?: Attempt;
  plan?: string | null;
  evidence?: Branch["evidence"];
  receipt: number | null;
  onReceipt: (index: number | null) => void;
  onLocate: () => void;
  children: ReactNode;
};

export default function ModelTranscript({ model, record, plan, evidence, receipt, onReceipt, onLocate, children }: Props) {
  const viewport = useRef<HTMLDivElement>(null);
  const highlight = useRef<HTMLElement>(null);
  const text = record?.text ?? "";
  const comment = record?.analysis?.comment ?? plan;
  const count = record?.chunks.length ?? 0;
  const index = receipt ?? count;
  const ms = record?.chunks[index - 1]?.ms ?? 0;

  function reveal() {
    const box = viewport.current;
    if (!box || !highlight.current) return;
    const bounds = highlight.current.getBoundingClientRect();
    const visible = box.getBoundingClientRect();
    if (bounds.top < visible.top || bounds.bottom > visible.bottom) box.scrollTop += bounds.top - visible.top - 24;
  }
  useLayoutEffect(() => {
    const box = viewport.current;
    if (!box) return;
    const resize = new ResizeObserver(() => { box.scrollTop = box.scrollHeight; });
    resize.observe(box);
    return () => resize.disconnect();
  }, []);
  useLayoutEffect(() => {
    const box = viewport.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [receipt, text, comment, evidence?.start, evidence?.end, children]);

  return <div className={styles.transcript}>
    <div className={styles.time}>
      {evidence && <button type="button" aria-label="근거 보기" title="원문에서 보기" onClick={reveal}><TextSearch size={15} /></button>}
      {count > 0 && <>
        <input aria-label="추론 수신 시점" type="range" min={0} max={count} value={index}
          aria-valuetext={`${(ms / 1000).toFixed(1)}초 · ${index}/${count}`} onChange={event => onReceipt(Number(event.target.value))} />
        <button type="button" aria-label="전체 보기" title="전체 보기" disabled={receipt === null} onClick={() => onReceipt(null)}><SkipForward size={14} /></button>
      </>}
    </div>
    <div className={styles.scrollText} ref={viewport} tabIndex={0} role="region" aria-label={`${model} 해설과 원문`}>
      {text && <div aria-label="제공자가 보낸 추론">{evidence ? <>{text.slice(0, evidence.start)}<mark ref={highlight} className={styles.mark}><button type="button" title="분석 보드에서 보기" onClick={onLocate}>{text.slice(evidence.start, evidence.end)}</button></mark>{text.slice(evidence.end)}</> : text}</div>}
      {comment && <p className={styles.comment} aria-label="착수 해설"><MessageSquare size={13} aria-hidden="true" />{comment}</p>}
      {children}
    </div>
  </div>;
}
