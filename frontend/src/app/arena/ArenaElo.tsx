import styles from "./arena-site.module.css";

export default function ArenaElo() {
  return <>
    <div className={styles.podium} aria-label="공식 순위 발표 전">
      {[2, 1, 3].map(rank => <div key={rank} className={styles.rankSlot} data-rank={rank}><span>#{rank}</span><div className={styles.rankMark}>—</div><strong>미정</strong><small>레이팅 미산정</small></div>)}
    </div>
    <div className={styles.eloChart}>
      <p>레이팅 변화</p><div className={styles.chartEmpty}><strong>아직 공식 Elo 레이팅이 없습니다.</strong><span>시즌별 순위 및 레이팅 추이는 공식 평가 데이터가 제공되면 표시됩니다.</span></div>
    </div>
  </>;
}
