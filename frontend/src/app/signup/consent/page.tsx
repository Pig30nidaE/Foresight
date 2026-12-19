"use client";

import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { signOut } from "next-auth/react";
import { disposeAnalysisQueueForUserKey } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AuthPanel } from "@/shared/components/signup/AuthPanel";
import { getSignupAccount, SIGN_IN_URL } from "@/shared/components/signup/signupAccount";
import { useSignupAccount } from "@/shared/components/signup/useSignupAccount";
import styles from "@/shared/components/signup/auth.module.css";
import { clearBackendJwtCache } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";

function SignupConsentContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { account, owner, authenticated, failed } = useSignupAccount("/");
  const client = useQueryClient();
  const { t } = useTranslation();
  const redirectedConflict = searchParams.get("code") === "email_conflict";
  const conflict = redirectedConflict || account?.email_conflict;
  const masked = account?.masked_conflict_email || (redirectedConflict && searchParams.get("email"));

  const action = useMutation({
    mutationFn: async (callbackUrl: string | null) => {
      if (callbackUrl) {
        if (owner) disposeAnalysisQueueForUserKey(owner);
        clearBackendJwtCache();
        await signOut({ callbackUrl });
        return;
      }
      // Another tab may have finished registration while this page was open.
      return getSignupAccount(client, owner);
    },
  });
  const busy = !authenticated || action.isPending;
  function accept() {
    action.mutate(null, {
      onSuccess: current => current?.signup_completed ? router.replace("/") : router.push("/signup"),
      // The registration form checks again, including when a session has expired.
      onError: () => router.push("/signup"),
    });
  }

  return (
    <AuthPanel title={t(conflict ? "signup.conflict.title" : "signupConsent.title")}>
      <p className={styles.description}>{t(conflict ? "signup.conflict.lead" : "signupConsent.desc")}</p>
      {conflict && (
        <p className={styles.error} role="alert">
          {masked ? t("signup.conflict.masked").replace("{email}", masked) : t("signup.conflict.default")}
        </p>
      )}
      {failed && !conflict && <p className={styles.error} role="alert">{t("postLogin.failed")}</p>}
      <div className={styles.actions}>
        <button type="button" className={styles.primary} disabled={busy} onClick={conflict ? () => action.mutate(SIGN_IN_URL) : accept}>
          {t(conflict ? "signup.conflict.ctaSignIn" : "signupConsent.accept")}
        </button>
        <button type="button" className={styles.secondary} disabled={busy} onClick={() => action.mutate("/")}>
          {t(conflict ? "signup.conflict.ctaHome" : "signupConsent.reject")}
        </button>
      </div>
    </AuthPanel>
  );
}

export default function SignupConsentPage() {
  const { t } = useTranslation();
  return (
    <Suspense fallback={<p role="status" className={styles.panel}>{t("forum.loadingShort")}</p>}>
      <SignupConsentContent />
    </Suspense>
  );
}
