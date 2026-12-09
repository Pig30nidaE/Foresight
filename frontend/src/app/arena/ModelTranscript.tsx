"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./arena.module.css";

export type AttemptText = { attempt: number; text: string; status?: string; latency?: number; version?: string; usage?: Record<string, number | null> };

type Props = { model: string; attempts: AttemptText[]; live: boolean };

export default function ModelTranscript({ model, attempts, live }: Props) {
  const viewport = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const [atEnd, setAtEnd] = useState(true);
  const last = attempts.at(-1);
  useEffect(() => {
    const node = viewport.current;
    if (!node) return;
    if (live && following.current) node.scrollTop = node.scrollHeight;
    setAtEnd(node.scrollHeight - node.scrollTop - node.clientHeight < 12);
  }, [live, last?.text, last?.attempt, last?.status]);

  function scrollToEnd() {
    if (viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight;
    following.current = true;
    setAtEnd(true);
  }
  return <div className={styles.transcript}>
    <div className={styles.transcriptHeading}><strong>공개 요약</strong>
      <button type="button" onClick={scrollToEnd} disabled={atEnd}>{live && atEnd ? "새 요약 따라가는 중" : "맨 아래로"}</button>
    </div>
    <div className={styles.scrollText} ref={viewport} tabIndex={0} role="region" aria-label={`${model} 공개 요약`} onScroll={(event) => {
      const node = event.currentTarget;
      following.current = node.scrollHeight - node.scrollTop - node.clientHeight < 12;
      setAtEnd(following.current);
    }}>
      {!attempts.length && <p>아직 이 모델의 차례가 없습니다.</p>}
      {attempts.map((item) => <div className={styles.attemptText} key={item.attempt}>
        <strong>시도 {item.attempt}</strong>{item.status && <span> · {item.status}</span>}
        <p>{item.text || (live && !item.status ? "공개 요약을 기다리고 있습니다." : "공개된 요약 없음.")}</p>
        {item.latency != null && <details><summary>호출 정보</summary><p>{item.latency.toLocaleString()}ms · {item.version}</p>
          {item.usage && <p>토큰: 입력 {item.usage.input_tokens ?? "—"} / 출력 {item.usage.output_tokens ?? "—"} (추론 {item.usage.reasoning_tokens ?? "—"})</p>}
        </details>}
      </div>)}
    </div>
  </div>;
}
