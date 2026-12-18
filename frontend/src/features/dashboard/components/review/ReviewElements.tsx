import { useLayoutEffect, useRef, type ReactNode } from "react";
import type { BothPlayersAnalysis, MoveTier } from "@/shared/types";
import { useTranslation } from "@/shared/lib/i18n";
import { gradeColors } from "./position";
import styles from "./review.module.css";

type IconName = "back" | "blitz" | "board" | "close" | "continuation" | "forum" | "list" | "next" | "prev"
  | "puzzle" | "share" | "share-light" | "sort" | "star" | "variation";

export function Icon({ name }: { name: IconName }) {
  return <span aria-hidden className={styles.icon} data-icon={name} style={{ maskImage: `url(/chess/review/${name}.svg)` }} />;
}

export function TierLabel({ tier }: { tier: MoveTier | null }) {
  const { t } = useTranslation();
  return (
    <span className={styles.tier} data-tier={tier}>
      {tier === "brilliant" ? <Icon name="star" /> : <i style={{ background: gradeColors[tier ?? "unclassified"] }} />}
      {tier ? t(`review.tier.${tier}`) : t("review.unclassified")}
    </span>
  );
}

export function PlayerColumns({ data, numbered }: { data: BothPlayersAnalysis; numbered?: boolean }) {
  const { t, language } = useTranslation();
  return (
    <div className={numbered ? styles.columns : styles.players}>
      {numbered && <span>{language === "en" ? "#" : "수"}</span>}
      {[data.white_analysis, data.black_analysis].map((player) => (
        <div key={player.color} className={styles.playerName} data-side={player.color}>
          <span>{t(`gh.card.${player.color}`)}</span>
          <b title={player.username}>{player.username}</b>
        </div>
      ))}
    </div>
  );
}

export function ReviewDialog({ label, className, onClose, children }: {
  label: string;
  className: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={label} className={className}
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => {
        if (event.target !== event.currentTarget) return;
        const { left, top, right, bottom } = event.currentTarget.getBoundingClientRect();
        if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) onClose();
      }}>
      {children}
    </dialog>
  );
}
