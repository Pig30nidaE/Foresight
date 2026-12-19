"use client";

import { Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AuthPanel } from "@/shared/components/signup/AuthPanel";
import { SIGN_IN_URL } from "@/shared/components/signup/signupAccount";
import styles from "@/shared/components/signup/auth.module.css";
import { useTranslation, type I18nKey } from "@/shared/lib/i18n";

const errors: Record<string, I18nKey> = {
  AccessDenied: "auth.error.AccessDenied",
  OAuthCallbackError: "auth.error.OAuthCallbackError",
  OAuthSignin: "auth.error.OAuthSignin",
  OAuthAccountNotLinked: "auth.error.OAuthAccountNotLinked",
};

function AuthErrorContent() {
  const params = useSearchParams();
  const router = useRouter();
  const { t } = useTranslation();
  const error = params.get("error") ?? "Unknown";
  const message = Object.hasOwn(errors, error) ? errors[error] : "auth.error.generic";

  return (
    <AuthPanel title={t("auth.error.title")}>
      <p role="alert" className={styles.description}>{t(message)} {t("auth.error.retryHint")}</p>
      <p className={styles.code}>code: {error}</p>
      <div className={styles.actions}>
        <a className={styles.primary} href={SIGN_IN_URL}>{t("auth.error.signInAgain")}</a>
        <button type="button" className={styles.secondary}
          onClick={() => window.history.length > 1 ? router.back() : router.push("/")}>
          {t("profilePublic.back")}
        </button>
        <Link className={styles.secondary} href="/">{t("nav.home")}</Link>
      </div>
    </AuthPanel>
  );
}

export default function AuthErrorPage() {
  const { t } = useTranslation();
  return (
    <Suspense fallback={<p role="status" className={styles.panel}>{t("forum.loadingShort")}</p>}>
      <AuthErrorContent />
    </Suspense>
  );
}
