import Image from "next/image";
import AvatarThumb from "@/shared/components/ui/AvatarThumb";
import { DEFAULT_AVATAR_PATH } from "@/shared/lib/avatarUrl";
import { useTranslation } from "@/shared/lib/i18n";
import type { MeProfile, ProfileCustomization, UserPublicProfile } from "./types";
import styles from "./banner.module.css";

export const badges = ["knight", "crown", "rook", "quill"] as const;
export const titles = ["tactician", "navigator", "strategist", "collector"] as const;
export const cosmetics = {
  background: ["forest", "orbit", "maple"],
  frame: ["brass", "moonlight", "ruby"],
  quill: ["swan", "lapis", "phoenix"],
} as const;

export const labels = {
  ko: {
    tactician: "전술의 설계자", navigator: "역전의 명수", strategist: "끝내기 장인", collector: "기보 수집가",
    knight: "기사의 눈", crown: "역전의 왕관", rook: "철벽의 룩", quill: "황금 깃펜",
    forest: "황금 숲", orbit: "별의 궤도", maple: "단풍 고개",
    brass: "황동 세공", moonlight: "월광", ruby: "루비 훈장",
    swan: "백조", lapis: "청금석", phoenix: "불사조",
  },
  en: {
    tactician: "Tactical architect", navigator: "Comeback master", strategist: "Endgame artisan", collector: "Game collector",
    knight: "Knight’s eye", crown: "Comeback crown", rook: "Fortress rook", quill: "Golden quill",
    forest: "Golden forest", orbit: "Starry orbit", maple: "Maple pass",
    brass: "Brass filigree", moonlight: "Moonlight", ruby: "Ruby medal",
    swan: "Swan", lapis: "Lapis", phoenix: "Phoenix",
  },
};

export function ProfilePhoto({ url, size }: { url?: string | null; size: number }) {
  const src = !url || url === DEFAULT_AVATAR_PATH ? "/chess/knight.png" : url;
  return (
    <span className={styles.photo} data-avatar={src.startsWith("/chess/") ? src : undefined} style={{ width: size }}>
      <AvatarThumb src={src} alt="" size={size} />
    </span>
  );
}

export function Badge({ id, size, label }: { id: ProfileCustomization["badges"][number]; size: number; label?: string }) {
  return <Image unoptimized src={`/chess/profile/${id}.png`} alt={label ?? ""} title={label} width={size} height={size} />;
}

type BannerProfile = MeProfile | UserPublicProfile;

export default function ProfileBanner({ profile, compact = false }: { profile: BannerProfile; compact?: boolean }) {
  const { language } = useTranslation();
  const { display_name: name, avatar_url, customization, collection_count: count } = profile;
  const { background, frame, title, badges: shown, quill } = customization;
  return (
    <div className={styles.container} data-compact={compact}>
      <div className={styles.banner} style={{ backgroundImage: `url(/chess/profile/${background}.png)` }}>
        <div className={styles.portrait}><ProfilePhoto url={avatar_url} size={134} /></div>
        <div className={styles.frame} style={{ backgroundImage: `url(/chess/profile/${frame}.png)` }} />
        <div className={styles.identity}>
          <div className={styles.title}>{labels[language][title]}</div>
          <p className={styles.name} title={name}>{name}</p>
          <div className={styles.badges}>{shown.map((id) => <Badge key={id} id={id} label={labels[language][id]} size={50} />)}</div>
        </div>
        <div className={styles.score}>
          <div className={styles.signature}>What Foresight!<Image unoptimized width={40} height={54} src={`/chess/review/${quill}.svg`} alt={labels[language][quill]} /></div>
          {count !== null && <div className={styles.count}>{count}<span>{language === "ko" ? "장" : count === 1 ? "card" : "cards"}</span></div>}
        </div>
      </div>
    </div>
  );
}
