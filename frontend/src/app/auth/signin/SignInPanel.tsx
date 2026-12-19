"use client";

import { useEffect, useState, type ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import { signIn } from "next-auth/react";
import { LoaderCircle, Sun } from "lucide-react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { AuthBrand } from "@/shared/components/signup/AuthPanel";
import { TermsModal } from "@/shared/components/signup/TermsModal";
import { useTranslation, type I18nKey } from "@/shared/lib/i18n";
import styles from "./signin.module.css";

const providers = [
  { id: "google", name: "Google" },
  { id: "discord", name: "Discord" },
  { id: "lichess", name: "Lichess" },
] as const;

type ProviderId = (typeof providers)[number]["id"];

const errors: Record<string, I18nKey> = {
  AccessDenied: "auth.error.AccessDenied",
  Callback: "auth.error.callback",
  OAuthSignin: "auth.error.oauthSignin",
  OAuthSignInError: "auth.error.OAuthSignin",
  OAuthCallback: "auth.error.oauthCallback",
  OAuthCallbackError: "auth.error.OAuthCallbackError",
  OAuthAccountNotLinked: "auth.error.OAuthAccountNotLinked",
  EmailCreateAccount: "auth.error.emailCreateAccount",
};

export default function SignInPanel({ enabledProviders, callbackUrl, error, children }: {
  enabledProviders: string[];
  callbackUrl: string;
  error?: string;
  children: ReactNode;
}) {
  const { t, language } = useTranslation();
  const { theme, applySettings } = useSettings();
  const [pending, setPending] = useState<ProviderId | null>(null);
  const [failed, setFailed] = useState(false);
  const dark = theme === "dark";
  const message = failed ? "auth.error.OAuthSignin" : error && (
    Object.hasOwn(errors, error) ? errors[error] : "auth.error.default"
  );

  // The provider's Back button can restore this page with the previous request still marked pending.
  useEffect(() => {
    const onReturn = (event: PageTransitionEvent) => {
      if (event.persisted) setPending(null);
    };
    window.addEventListener("pageshow", onReturn);
    return () => window.removeEventListener("pageshow", onReturn);
  }, []);

  async function connect(id: ProviderId) {
    setPending(id);
    setFailed(false);
    try {
      const target = new URL(callbackUrl, window.location.origin);
      const redirectTo = target.origin === window.location.origin ? target.href : "/post-login";
      await signIn(id, { redirectTo });
    } catch {
      setPending(null);
      setFailed(true);
    }
  }

  return (
    <main className={styles.page} id="main-content" lang={language}>
      <header className={styles.toolbar}>
        <Link href="/">
          <Image src="/chess/auth/arrow-left.svg" width={17} height={17} alt="" unoptimized />
          {t("auth.error.backHome")}
        </Link>
        <div className={styles.settings}>
          <button type="button" onClick={() => applySettings({ language: language === "ko" ? "en" : "ko" })}>
            {language === "ko" ? "English" : "한국어"}
          </button>
          <button type="button" onClick={() => applySettings({ theme: dark ? "light" : "dark" })}
            aria-label={t(dark ? "settings.theme.light" : "settings.theme.dark")}>
            {dark ? <Sun size={18} aria-hidden /> : <Image src="/chess/auth/moon.svg" width={18} height={18} alt="" unoptimized />}
          </button>
        </div>
      </header>

      {children}
      <section className={styles.panel} aria-labelledby="signin-title">
        <AuthBrand />
        <h1 id="signin-title">{t("signin.title")}</h1>
        {message && !pending && <p role="alert" className={styles.error}>{t(message)}</p>}
        <div className={styles.providers} aria-busy={pending !== null}>
          {providers.map(({ id, name }) => {
            const enabled = enabledProviders.includes(id);
            const active = pending === id;
            const label = !enabled ? "signin.unavailable" : active ? "signin.signingIn" : "signin.signInWith";
            return (
              <button key={id} type="button" disabled={!enabled || pending !== null}
                className={styles.provider} data-provider={id} aria-busy={active} onClick={() => connect(id)}>
                <Image src={`/chess/auth/${id}.svg`} alt="" width={22} height={22} unoptimized />
                <span>{t(label).replace("{provider}", name)}</span>
                {active && <LoaderCircle size={18} className="motion-safe:animate-spin" aria-hidden />}
              </button>
            );
          })}
        </div>
        <p className={styles.note}>{t(enabledProviders.length ? "signin.signUpPrompt" : "signin.error.noProviders")}</p>
        <TermsModal className={styles.terms}>{t("signin.terms")}</TermsModal>
      </section>
    </main>
  );
}
