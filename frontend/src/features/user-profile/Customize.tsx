import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight, Check, ChevronRight, LockKeyhole } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { PROFILE_UNLOCKS, type MeProfile, type ProfileCustomization } from "./types";
import { ErrorMessage, ProfileDialog } from "./controls";
import ProfileBanner, { Badge, badges, cosmetics, labels, ProfilePhoto, titles } from "./ProfileBanner";
import PhotoDialog from "./PhotoDialog";
import { useProfileUpdate } from "./useProfileUpdate";
import styles from "./settings.module.css";
import ui from "./profile.module.css";

type Choice = keyof typeof cosmetics;
const categories = ["background", "frame", "quill"] as const;
const categoryLabels = {
  ko: { background: "배경 카드", frame: "테두리", quill: "깃펜" },
  en: { background: "Background", frame: "Frame", quill: "Quill" },
};

function Swatch({ category, id }: { category: Choice; id: ProfileCustomization[Choice] }) {
  return (
    <span className={styles.swatch} data-kind={category} aria-hidden="true">
      {category === "quill" ? (
        <>
          <Image unoptimized width={42} height={56} src={`/chess/review/${id}.svg`} alt="" />
          <span>What Foresight!</span>
        </>
      ) : (
        <>
          <Image unoptimized width={319} height={65} src={`/chess/profile/${id}.png`} alt="" />
          {category === "frame" && <Image unoptimized width={84} height={40} src={`/chess/profile/motif-${id}.png`} alt="" />}
        </>
      )}
    </span>
  );
}

export default function Customize({ profile }: { profile: MeProfile }) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const names = labels[language];
  const [dialog, setDialog] = useState<"photo" | "title" | "badges" | null>(null);
  const [selected, setSelected] = useState(profile.customization.badges);
  const { customization, collection_count: count } = profile;
  const save = useProfileUpdate();
  const close = () => { setDialog(null); save.reset(); };
  const progress = (id: keyof typeof PROFILE_UNLOCKS) => {
    const required = PROFILE_UNLOCKS[id];
    if (!required) return ko ? "기본 제공" : "Included";
    if (required <= count) return ko ? "획득 완료" : "Unlocked";
    return ko ? `명수 카드 ${count} / ${required}장` : `${count} / ${required} cards`;
  };
  const apply = (patch: Partial<ProfileCustomization>) => {
    save.mutate({ customization: { ...customization, ...patch } }, { onSuccess: () => setDialog(null) });
  };
  const feedback = <ErrorMessage error={save.error} fallback={t("mypage.error.profileSave")} />;
  const titleLabel = ko ? "대표 칭호" : "Featured title";
  const badgeLabel = ko ? "전시 배지" : "Display badges";
  const accountUrl = "/mypage?tab=account";

  return (
    <section className="pt-5">
      <ProfileBanner profile={profile} />
      <div className={styles.customize}>
        <section aria-busy={save.isPending}>
          <header className={ui.heading}>
            <h2>{ko ? "프로필 꾸미기" : "Customize profile"}</h2>
            <Link href="/mypage" className="inline-flex items-center gap-2 px-2 py-2 text-sm font-medium text-chess-analysis">{ko ? "프로필 보기" : "View profile"}<ArrowRight size={16} /></Link>
          </header>
          {categories.map((category) => (
            <div key={category} className={styles.choices} role="group" aria-label={categoryLabels[language][category]}>
              <h3>{categoryLabels[language][category]}</h3>
              {cosmetics[category].map((id) => {
                const locked = count < PROFILE_UNLOCKS[id];
                const active = customization[category] === id;
                return (
                  <button type="button" key={id} className={styles.choice} disabled={locked || save.isPending} aria-pressed={active}
                    title={locked ? progress(id) : names[id]} onClick={() => { if (!active) apply({ [category]: id }); }}>
                    <Swatch category={category} id={id} />
                    {active && <span className={styles.check}><Check size={13} /></span>}
                    <span>{names[id]}</span>
                    {locked && <span className={styles.lock}><LockKeyhole size={13} />{progress(id)}</span>}
                  </button>
                );
              })}
            </div>
          ))}
          {!dialog && feedback}
          <p className="sr-only" role="status">{save.isPending ? t("mypage.saving") : save.isSuccess ? t("mypage.flash.profileSaved") : ""}</p>
        </section>
        <section>
          <header className={ui.heading}><h2>{ko ? "계정 설정" : "Account settings"}</h2></header>
          <button type="button" className={styles.row} onClick={() => setDialog("photo")} aria-haspopup="dialog" disabled={save.isPending}>
            <b>{t("profile.photo")}</b><ProfilePhoto url={profile.avatar_url} size={44} /><ChevronRight />
          </button>
          <Link className={styles.row} href={`${accountUrl}#nickname`}><b>{t("mypage.label.nickname")}</b><strong>{profile.display_name}</strong><ChevronRight /></Link>
          <button type="button" className={styles.row} onClick={() => setDialog("title")} aria-haspopup="dialog" disabled={save.isPending}>
            <b>{titleLabel}</b><span>{names[customization.title]}</span><ChevronRight />
          </button>
          <button type="button" className={styles.row} onClick={() => { setSelected(customization.badges); setDialog("badges"); }} aria-haspopup="dialog" disabled={save.isPending}>
            <b>{badgeLabel}</b>
            <span className="flex min-w-0 gap-1.5">{customization.badges.map((badge) => <Badge key={badge} id={badge} size={36} />)}</span>
            <ChevronRight />
          </button>
          <Link className={styles.row} href={accountUrl}><b>{ko ? "계정 관리" : "Manage account"}</b><small>{ko ? "연결 계정 · 로그아웃" : "Linked accounts · Sign out"}</small><ChevronRight /></Link>
        </section>
      </div>
      {dialog === "photo" && <PhotoDialog avatar={profile.avatar_url} onClose={close} />}
      {dialog === "title" && (
        <ProfileDialog title={titleLabel} onClose={close} width={496}>
          {titles.map((id, i) => {
            const locked = count < PROFILE_UNLOCKS[id];
            const active = customization.title === id;
            return (
              <button type="button" className={styles.title} key={id} aria-pressed={active} disabled={locked || save.isPending} onClick={() => active ? close() : apply({ title: id })}>
                <Badge id={badges[i]} size={48} />
                <span className="flex-1"><b>{names[id]}</b><small>{progress(id)}</small></span>
                {locked ? <LockKeyhole size={16} /> : active ? <Check size={18} /> : null}
              </button>
            );
          })}
          {feedback}
        </ProfileDialog>
      )}
      {dialog === "badges" && (
        <ProfileDialog title={badgeLabel} onClose={close} width={510}>
          <div className={styles.badges}>
            {badges.map((id) => {
              const locked = count < PROFILE_UNLOCKS[id];
              const checked = selected.includes(id);
              return (
                <button type="button" key={id} aria-pressed={checked} disabled={locked || save.isPending}
                  onClick={() => setSelected(checked ? selected.filter((value) => value !== id) : [...selected, id])}>
                  <Badge id={id} size={72} />{names[id]}
                  {locked ? <small><LockKeyhole size={13} /> {progress(id)}</small> : <span>{checked && <Check size={15} />}</span>}
                </button>
              );
            })}
          </div>
          {feedback}
          <button className={`${ui.primary} w-full`} disabled={save.isPending} onClick={() => apply({ badges: selected })}>{ko ? "완료" : "Done"}</button>
        </ProfileDialog>
      )}
    </section>
  );
}
