"use client";

import { useArenaLeague } from "@/features/arena/data/queries";
import styles from "./catalog.module.css";
import ModelLink from "./ModelLink";

export default function LeagueTable({ id }: { id?: string }) {
  const { data: league, isPending, isError } = useArenaLeague(id);
  if (isPending) return <p className={styles.empty}>리그를 불러오는 중입니다.</p>;
  if (isError && !league) return <p className={styles.empty} role="alert">리그를 불러오지 못했습니다.</p>;
  if (!league) return <p className={styles.empty}>아직 시작한 리그가 없습니다.</p>;
  return <>
    <div className={styles.tableWrap}><table className={styles.table}>
      <thead><tr>{["모델", "순위", "승점", "승 / 무 / 패", "진행"].map(title => <th key={title}>{title}</th>)}</tr></thead>
      <tbody>{league.standings.map(row => <tr key={row.model}>
        <td><ModelLink model={row.model} /></td>
        <td>{row.played ? 1 + league.standings.filter(other => other.points > row.points).length : "—"}</td>
        <td><strong>{row.points}</strong></td>
        <td>{row.wins} / {row.draws} / {row.losses}</td>
        <td>{row.played + row.unscored} / {row.total}{row.unscored ? ` (무효 ${row.unscored})` : ""}</td>
      </tr>)}</tbody>
    </table></div>
    <p className={styles.description}>승 3점, 무 1점, 패 0점입니다. 중단되거나 호출 한도에 도달한 대국은 무효로 표시하고 승점에 넣지 않습니다.</p>
  </>;
}
