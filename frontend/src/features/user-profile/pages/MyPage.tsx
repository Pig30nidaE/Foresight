"use client";

import { Suspense, useEffect } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";
import { Settings2 } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { useMyProfile } from "../useMyProfile";
import { ErrorMessage, Loading } from "../controls";
import Collection from "../Collection";
import MyActivity from "../Activity";
import styles from "../profile.module.css";

const Games = dynamic(() => import("../Games"), { loading: Loading });
const Report = dynamic(() => import("../Report"), { loading: Loading });
const Studies = dynamic(() => import("../Studies"), { loading: Loading });
const Customize = dynamic(() => import("../Customize"), { loading: Loading });
const Account = dynamic(() => import("../Account"), { loading: Loading });

const tabs = [
  ["profile", "프로필", "Profile"],
  ["games", "분석한 대국", "Analyzed games"],
  ["report", "분석 리포트", "Report"],
  ["studies", "내 연구", "My studies"],
  ["settings", "계정 설정", "Account settings"],
] as const;

function ProfileTabs() {
  const { t, language } = useTranslation();
  const { status } = useSession();
  const router = useRouter();
  const tab = useSearchParams().get("tab");
  const active = tab === "account" ? "settings" : tabs.find(([key]) => key === tab)?.[0] ?? "profile";
  const { data: profile, isPending, error, refetch } = useMyProfile();

  useEffect(() => {
    if (status === "unauthenticated") router.replace("/api/auth/signin?callbackUrl=%2Fpost-login");
  }, [router, status]);

  if (status !== "authenticated" || isPending) return <Loading />;
  if (!profile) return <ErrorMessage error={error} retry={refetch} />;
  if (!profile.signup_completed) {
    return (
      <div className={styles.empty}>
        <p>{t("mypage.incompleteHint")}</p>
        <Link href="/signup/consent">{t("mypage.cta.consent")}</Link>
        <Link href="/signup">{t("mypage.cta.nickname")}</Link>
      </div>
    );
  }

  return (
    <div className={styles.page} key={profile.id}>
      <header className={styles.navigation}>
        <h1>{t("mypage.title")}</h1>
        <nav className={styles.menu} aria-label={t("mypage.title")}>
          {tabs.map(([key, ko, en]) => (
            <Link key={key} href={key === "profile" ? "/mypage" : `/mypage?tab=${key}`} aria-current={key === active ? "page" : undefined}>
              {key === "settings" && <Settings2 size={15} aria-hidden />}{language === "ko" ? ko : en}
            </Link>
          ))}
        </nav>
      </header>
      {active === "profile" && <><Collection profile={profile} /><MyActivity userId={profile.id} /></>}
      {active === "games" && <Games userId={profile.id} />}
      {active === "report" && <Report profile={profile} />}
      {active === "studies" && <Studies userId={profile.id} />}
      {tab === "settings" && <Customize profile={profile} />}
      {tab === "account" && <Account profile={profile} />}
    </div>
  );
}

export default function MyPage() {
  return <Suspense fallback={<Loading />}><ProfileTabs /></Suspense>;
}
