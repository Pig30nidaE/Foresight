import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { signOut, useSession } from "next-auth/react";
import { disposeAnalysisQueueForUserKey } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { Check, ChevronDown, LogOut, Pencil, X } from "lucide-react";
import SettingsModal from "@/shared/components/settings/SettingsModal";
import { useTranslation } from "@/shared/lib/i18n";
import { clearBackendJwtCache } from "@/shared/lib/backendJwt";
import { formatPostDateTime } from "@/shared/lib/formatLocaleDate";
import { ErrorMessage, ProfileDialog } from "./controls";
import { useProfileUpdate } from "./useProfileUpdate";
import type { MeProfile } from "./types";
import ProfileBanner, { ProfilePhoto } from "./ProfileBanner";
import LinkedNames from "./LinkedNames";
import PhotoDialog from "./PhotoDialog";
import styles from "./settings.module.css";
import ui from "./profile.module.css";

const settingsUrl = "/mypage?tab=settings";
const countries = "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO KE KG KH KI KM KN KP KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" ");

function CountryDialog({ code, onSelect, onClose }: { code: string | null; onSelect: (value: string | null) => void; onClose: () => void }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const names = new Intl.DisplayNames(language, { type: "region" });
  return (
    <ProfileDialog title={ko ? "국가" : "Country"} onClose={onClose} width={470}>
      {["KR", "JP", "US", null].map((value) => (
        <button type="button" key={value ?? "none"} className="flex min-h-[54px] w-full items-center justify-between border-b border-chess-border text-base"
          aria-pressed={code === value} onClick={() => onSelect(value)}>
          {value ? names.of(value) : (ko ? "표시 안 함" : "Not specified")}{code === value && <Check size={16} />}
        </button>
      ))}
      <select className={`${ui.field} mt-3`} aria-label={ko ? "다른 국가" : "Other countries"} defaultValue={code && countries.includes(code) ? code : ""} onChange={(e) => onSelect(e.target.value)}>
        <option disabled value="">{ko ? "다른 국가" : "Other countries"}</option>
        {countries.map((value) => <option key={value} value={value}>{names.of(value)}</option>)}
      </select>
    </ProfileDialog>
  );
}

function BasicInfo({ profile }: { profile: MeProfile }) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const router = useRouter();
  const [dialog, setDialog] = useState<"photo" | "country" | null>(null);
  const [editedName, setName] = useState<string>();
  const [editedCountry, setCountry] = useState<string | null>();
  const [editedPublic, setPublic] = useState<boolean>();
  const [editedCards, setShareCards] = useState<boolean>();
  const name = editedName ?? profile.display_name;
  const country = editedCountry === undefined ? profile.country_code : editedCountry;
  const isPublic = editedPublic ?? profile.profile_public;
  const shareCards = editedCards ?? profile.collection_public;
  // The settings tab is a separate, lazily loaded view. When disconnected,
  // discard the edits locally rather than navigating to a browser error page.
  function cancelOffline(event: { preventDefault(): void }) {
    if (navigator.onLine) return;
    event.preventDefault();
    if (save.isPending) return;
    setName(undefined);
    setCountry(undefined);
    setPublic(undefined);
    setShareCards(undefined);
    save.reset();
  }
  const nextChange = profile.display_name_change_available_at;
  const [locked, setLocked] = useState(() => !!nextChange && Date.parse(nextChange) > Date.now());
  const save = useProfileUpdate();

  useEffect(() => {
    if (!locked || !nextChange) return;
    let timer: number;
    const scheduleUnlock = () => {
      const remaining = Date.parse(nextChange) - Date.now();
      if (remaining <= 0) setLocked(false);
      else timer = window.setTimeout(scheduleUnlock, Math.min(remaining, 2_147_483_647));
    };
    scheduleUnlock();
    return () => window.clearTimeout(timer);
  }, [locked, nextChange]);

  return (
    <section>
      <header className={ui.heading}>
        <h2>{ko ? "기본 정보" : "Basic information"}</h2>
        <Link aria-label={ko ? "닫기" : "Close"} className={ui.icon} href={settingsUrl} onNavigate={cancelOffline}><X size={20} /></Link>
      </header>
      <button type="button" className="my-5 flex items-center gap-5 text-sm font-medium text-chess-accent" disabled={save.isPending} onClick={() => setDialog("photo")} aria-haspopup="dialog">
        <ProfilePhoto url={profile.avatar_url} size={92} />
        <span className="flex items-center gap-2">{ko ? "사진 변경" : "Change photo"}<Pencil size={16} /></span>
      </button>
      <form className={styles.basicForm} onSubmit={(e) => {
        e.preventDefault();
        if (save.isPending) return;
        // Saving a country or nickname must never re-publish a profile hidden in another tab.
        const patch = {
          ...(!locked && name.trim() !== profile.display_name && { display_name: name.trim() }),
          ...(country !== profile.country_code && { country_code: country }),
          ...(isPublic !== profile.profile_public && { profile_public: isPublic }),
          ...((isPublic !== profile.profile_public || (isPublic && shareCards !== profile.collection_public))
            && { collection_public: isPublic && shareCards }),
        };
        if (Object.keys(patch).length) save.mutate(patch, { onSuccess: () => router.push(settingsUrl) });
        else if (navigator.onLine) router.push(settingsUrl);
        else cancelOffline(e);
      }}>
        <label>
          {t("mypage.label.nickname")}
          <input id="nickname" className={ui.field} autoComplete="nickname" value={name} disabled={locked || save.isPending} minLength={2} maxLength={50} required onChange={(e) => setName(e.target.value)} />
          {locked && nextChange && <small>{t("mypage.nicknameCooldownHint").replace("{at}", formatPostDateTime(nextChange, language))}</small>}
        </label>
        <div>
          <span id="country-label">{ko ? "국가" : "Country"}</span>
          <button type="button" className={`${ui.field} flex items-center justify-between`} disabled={save.isPending} aria-haspopup="dialog" aria-labelledby="country-label country-name" onClick={() => setDialog("country")}>
            <span id="country-name">{country ? new Intl.DisplayNames(language, { type: "region" }).of(country) : (ko ? "표시 안 함" : "Not specified")}</span><ChevronDown size={14} />
          </button>
        </div>
        <fieldset className="space-y-2 text-sm" disabled={save.isPending}>
          <label className="flex items-center gap-2"><input type="checkbox" checked={isPublic} onChange={(e) => { setPublic(e.target.checked); if (!e.target.checked) setShareCards(false); }} />{t("mypage.profilePublic")}</label>
          <label className="flex items-center gap-2"><input type="checkbox" disabled={!isPublic} checked={isPublic && shareCards} onChange={(e) => setShareCards(e.target.checked)} />{ko ? "명수 컬렉션과 카드 수 공개" : "Show my Brilliant collection and card count"}</label>
        </fieldset>
        <ErrorMessage error={save.error} fallback={t("mypage.error.profileSave")} />
        <div className="flex gap-3">
          <button className={`${ui.primary} min-h-12 flex-1`} type="submit" disabled={save.isPending || (!locked && name.trim().length < 2)}>{save.isPending ? t("mypage.saving") : t("mypage.save")}</button>
          <Link className={`${ui.secondary} w-28`} href={settingsUrl} onNavigate={cancelOffline}>{t("settings.cancel")}</Link>
        </div>
      </form>
      {dialog === "photo" && <PhotoDialog avatar={profile.avatar_url} onClose={() => setDialog(null)} />}
      {dialog === "country" && <CountryDialog code={country} onSelect={(value) => { setCountry(value); setDialog(null); }} onClose={() => setDialog(null)} />}
    </section>
  );
}

export default function Account({ profile }: { profile: MeProfile }) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const [settings, showSettings] = useState(false);
  const { data: session } = useSession();
  function logOut() {
    const key = sessionUserKey(session);
    if (key) disposeAnalysisQueueForUserKey(key);
    clearBackendJwtCache();
    void signOut({ redirectTo: "/" });
  }
  const edit = ko ? "프로필 꾸미기" : "Customize profile";
  return (
    <div className={styles.account}>
      <BasicInfo key={profile.display_name_change_available_at} profile={profile} />
      <section className="min-w-0">
        <header className={ui.heading}>
          <h2>{edit}</h2>
          <Link href={settingsUrl} className="flex items-center gap-3 p-2 text-sm font-medium text-chess-accent">{ko ? "편집" : "Edit"}<Pencil size={16} /></Link>
        </header>
        <Link href={settingsUrl} className="my-8 block" aria-label={edit}><ProfileBanner profile={profile} compact /></Link>
        <LinkedNames profile={profile} />
        <div className="flex min-h-[70px] flex-wrap items-center justify-between gap-3 text-sm font-medium text-chess-muted">
          <Link href="/policy?tab=privacy">{ko ? "개인정보처리방침" : "Privacy policy"}</Link>
          <button type="button" className="flex items-center gap-3 px-2 py-2 text-chess-accent" onClick={logOut}>{t("nav.signOut")}<LogOut size={17} /></button>
        </div>
        <div className="flex items-center justify-between text-sm text-chess-muted">
          <button type="button" className="py-2" onClick={() => showSettings(true)}>{t("mypage.appSettings")}</button>
          <Link className="px-2 py-2" href="/mypage/withdraw">{t("mypage.withdraw.openSurvey")}</Link>
        </div>
      </section>
      <SettingsModal open={settings} onClose={() => showSettings(false)} />
    </div>
  );
}
