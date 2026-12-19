import { useRef, useState } from "react";
import { Check, Upload } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { DEFAULT_AVATAR_PATH } from "@/shared/lib/avatarUrl";
import { ErrorMessage, ProfileDialog } from "./controls";
import { ProfilePhoto } from "./ProfileBanner";
import { useProfileUpdate } from "./useProfileUpdate";
import ui from "./profile.module.css";

const presets = [
  ["/chess/knight.png", "클럽 나이트", "Club knight"],
  ["/chess/pieces/wN.svg", "백 나이트", "White knight"],
  ["/chess/pieces/bQ.svg", "흑 퀸", "Black queen"],
  ["/chess/pieces/wR.svg", "백 룩", "White rook"],
] as const;

export default function PhotoDialog({ avatar, onClose }: { avatar?: string | null; onClose: () => void }) {
  const { t, language } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const [tooLarge, setTooLarge] = useState(false);
  const save = useProfileUpdate();
  const current = !avatar || avatar === DEFAULT_AVATAR_PATH ? presets[0][0] : avatar;

  return (
    <ProfileDialog title={t("profile.photo")} onClose={onClose} width={462}>
      <fieldset disabled={save.isPending}>
        <div className="grid grid-cols-4 items-start gap-3 py-2">
          {presets.map(([src, ko, en], index) => (
            <button key={src} className="flex min-w-0 flex-col items-center gap-2" aria-label={language === "ko" ? ko : en}
              aria-pressed={current === src} onClick={() => save.mutate(index === 0 ? { use_site_default_avatar: true } : { avatar_url: src }, { onSuccess: onClose })}>
              <ProfilePhoto url={src} size={76} />
              {current === src && <Check size={17} className="text-chess-analysis" />}
            </button>
          ))}
        </div>
        <input type="file" className="hidden" ref={input} accept="image/jpeg,image/png,image/gif,image/webp" onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          setTooLarge(file.size > 5 * 1024 * 1024);
          if (file.size <= 5 * 1024 * 1024) save.mutate(file, { onSuccess: onClose });
        }} />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-chess-border pt-4 text-sm">
          <button type="button" className={ui.primary} onClick={() => input.current?.click()}><Upload size={16} />{t("profile.chooseImage")}</button>
          <button type="button" className="min-h-10 text-chess-accent" onClick={() => save.mutate({ restore_oauth_avatar: true }, { onSuccess: onClose })}>{t("profile.restoreOAuthPhoto")}</button>
        </div>
        <p className="mt-2 text-xs text-chess-muted">PNG, JPG, GIF, WebP · 5 MB</p>
      </fieldset>
      {tooLarge && <p role="alert" className="text-sm text-chess-accent">{t("mypage.error.imageSize")}</p>}
      {save.isPending && <p role="status">{t("mypage.saving")}</p>}
      <ErrorMessage error={save.error} fallback={t("mypage.error.avatarChange")} />
    </ProfileDialog>
  );
}
