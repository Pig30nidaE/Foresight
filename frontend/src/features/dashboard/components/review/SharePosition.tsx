import Link from "next/link";
import { useTranslation } from "@/shared/lib/i18n";
import type { AnalyzedMove, BothPlayersAnalysis } from "@/shared/types";
import ChessBoard from "../ChessBoard";
import { Icon, ReviewDialog, TierLabel } from "./ReviewElements";
import { notation, squares, type Side } from "./position";
import styles from "./review.module.css";

export default function SharePosition({ data, moves, index, orientation, gameInfo, onClose, onNotation }: {
  data: BothPlayersAnalysis;
  moves: AnalyzedMove[];
  index: number;
  orientation: Side;
  gameInfo: string;
  onClose: () => void;
  onNotation: () => void;
}) {
  const { t, language } = useTranslation();
  const en = language === "en";
  const title = en ? "Share position" : "국면 공유";
  const move = moves[index];
  const player = move.color === "white" ? data.white_analysis : data.black_analysis;
  const continuation = moves.slice(index + 1, index + 5).map((item, i) =>
    !i || item.color === "white" ? notation(item) : item.san).join(" ");
  const query = new URLSearchParams({ fen: move.fen_after });
  return (
    <ReviewDialog label={title} className={styles.share} onClose={onClose}>
      <div className={styles.sheet}>
        <header>
          <button type="button" onClick={onClose}><Icon name="back" />{en ? "Game review" : "게임 분석"}</button>
          <h2>{title}</h2>
          <button type="button" onClick={onClose}><Icon name="close" />{t("ga.close")}</button>
        </header>
        <div className={styles.paper}>
          <ChessBoard shared fen={move.fen_after} size={448} orientation={orientation} lastMove={squares(move.uci)} />
          <div className={styles.inscription}>
            <div className={styles.brand}>Foresight Chess</div>
            {move.tier === "brilliant" && <div className={styles.autograph}>What Foresight<span>!</span></div>}
            <div className={styles.shareMove}>
              <strong>{notation(move)}{move.annotation}</strong>
              <TierLabel tier={move.tier} />
            </div>
            {data.opening?.name && <p>{data.opening.name}</p>}
            {continuation && <p className={styles.continuation}>{continuation}</p>}
            <div className={styles.byline}><b>{player.username}</b><span>{gameInfo}</span></div>
          </div>
        </div>
        <div className={styles.actions}>
          <Link href={`/lab/analysis?${query}`} prefetch={false}><Icon name="board" />{en ? "Open in Lab" : "분석에서 열기"}</Link>
          <button type="button" className={styles.outline} onClick={onNotation}><Icon name="list" />{en ? "View moves" : "기보 보기"}</button>
          <Link href={`/forum?compose=1&${query}`} prefetch={false}><Icon name="forum" />{en ? "Share to forum" : "포럼에 공유"}</Link>
        </div>
      </div>
    </ReviewDialog>
  );
}
