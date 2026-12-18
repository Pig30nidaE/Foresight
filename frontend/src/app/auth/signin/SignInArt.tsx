import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import styles from "./signin.module.css";

// Philidor Defense after 5. Nxe5.
const position = "rn1qkbnr/ppp2p1p/3p2p1/4N3/2B1P1b1/2N5/PPPP1PPP/R1BQK2R b KQkq - 0 5";

export default function SignInArt() {
  return (
    <div className={styles.art} aria-hidden="true">
      <div className={styles.crop}>
        <PositionThumbnail fen={position} className={styles.board} />
      </div>
      <p lang="en">Think beyond<br />the next move</p>
    </div>
  );
}
