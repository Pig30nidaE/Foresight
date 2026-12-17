"use client";

import { useState } from "react";
import { useArenaRecords } from "@/features/arena/data/queries";
import type { RecordClock } from "@/features/arena/data/types";
import ModelLink from "./ModelLink";
import { ClockFilter, percent, seconds, winRate } from "./records/record-format";
import styles from "./catalog.module.css";

export default function RecordsTable() {
  const [clock, setClock] = useState<RecordClock>("all");
  const { data: models, isPending, isError } = useArenaRecords(clock);
  return <>
    <ClockFilter value={clock} onChange={setClock} />
    {isPending && <p className={styles.empty}>전적을 불러오는 중입니다.</p>}
    {isError && !models && <p className={styles.empty} role="alert">전적을 불러오지 못했습니다.</p>}
    {models?.length === 0 && <p className={styles.empty}>이 조건으로 끝난 대국이 없습니다.</p>}
    {models && models.length > 0 && <div className={styles.tableWrap}><table className={styles.table}>
      <thead><tr>{["모델", "대국", "승 / 무 / 패", "승률", "정확도", "실수", "평균 착수 시간"].map(title => <th key={title}>{title}</th>)}</tr></thead>
      <tbody>{models.map(row => <tr key={row.model}>
        <td><ModelLink model={row.model} /></td>
        <td>{row.games}{row.void ? ` (무효 ${row.void})` : ""}</td>
        <td>{row.wins} / {row.draws} / {row.losses}</td>
        <td><strong>{winRate(row)}</strong></td>
        <td>{percent(row.accuracy)}</td>
        <td>{row.mistakes}</td>
        <td>{seconds(row.average_move_ms)}</td>
      </tr>)}</tbody>
    </table></div>}
    <p className={styles.description}>리그와 개별 대국을 모두 합친 전적입니다. 승률은 무승부를 반 승으로 계산합니다. 상대와 프롬프트, 시간 조건이 서로 다르므로 공식 순위는 아닙니다.</p>
  </>;
}
