import styles from "./arena.module.css";

export default function KingMark({ mate, square }: { mate: boolean; square: string }) {
  return <span className={styles.kingMark} data-check={mate ? "mate" : "check"} role="img"
    aria-label={`${square} ${mate ? "체크메이트" : "체크"}`}>
    {mate && <span>#</span>}
  </span>;
}
