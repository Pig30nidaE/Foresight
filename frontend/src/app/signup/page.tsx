"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { AuthPanel } from "@/shared/components/signup/AuthPanel";
import { TermsModal } from "@/shared/components/signup/TermsModal";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { myProfileKey } from "@/features/user-profile/useMyProfile";
import { completeSignup, SIGN_IN_URL } from "@/shared/components/signup/signupAccount";
import { useSignupAccount } from "@/shared/components/signup/useSignupAccount";
import styles from "@/shared/components/signup/auth.module.css";
import { apiErrorDetail, isNetworkFailure } from "@/shared/lib/apiErrorDetail";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";

export default function SignupPage() {
  const router = useRouter();
  const { t } = useTranslation();
  const { account, failed, authenticated, owner } = useSignupAccount(SIGN_IN_URL);
  const client = useQueryClient();
  const [displayName, setDisplayName] = useState("");
  const [agree, setAgree] = useState(false);
  const [invalidName, setInvalidName] = useState(false);
  const signup = useMutation({
    mutationFn: async (name: string) => {
      const token = await getBackendJwt();
      if (!token) throw new Error(t("signup.error.noToken"));
      return completeSignup(token, name, agree);
    },
    onSuccess: async profile => {
      const queryKey = myProfileKey(owner);
      await client.cancelQueries({ queryKey });
      client.setQueryData(queryKey, profile);
    },
  });
  const busy = signup.isPending || signup.isSuccess;
  const error = invalidName ? t("signup.error.nicknameRule")
    : isNetworkFailure(signup.error) ? t("signup.error.connection") : signup.error && apiErrorDetail(signup.error);
  const conflict = Boolean(account?.email_conflict);
  const disabled = !authenticated || busy || conflict || !agree;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const normalizedName = displayName.replace(/\s+/g, " ").trim();
    if (!/^[\p{L}\p{N}_][\p{L}\p{N} ._-]{1,49}$/u.test(normalizedName)) {
      setInvalidName(true);
      return;
    }
    setInvalidName(false);
    signup.mutate(normalizedName, { onSuccess: () => router.replace("/") });
  }

  return (
    <AuthPanel title={t("signup.title")}>
      <p className={styles.description}>{t("signup.desc")}</p>
      {conflict && (
        <p className={styles.error} role="alert">
          {account?.masked_conflict_email
            ? t("signup.conflict.masked").replace("{email}", account.masked_conflict_email)
            : t("signup.conflict.default")}
        </p>
      )}
      <form className={styles.form} onSubmit={onSubmit} aria-busy={busy}>
        <label className={styles.nickname}>
          {t("signup.nickname")}
          <input
            type="text"
            required
            minLength={2}
            maxLength={50}
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            autoComplete="username"
            spellCheck={false}
            disabled={conflict || busy}
          />
        </label>
        <div>
          <TermsModal className={styles.terms}>{t("signup.terms.view")}</TermsModal>
          <label className={styles.agreement}>
            <input
              type="checkbox"
              required
              checked={agree}
              onChange={(event) => setAgree(event.target.checked)}
              disabled={conflict || busy}
            />
            {t("signup.terms.agree")}
          </label>
        </div>
        {(error || failed) && <p className={styles.error} role="alert">{error || t("postLogin.failed")}</p>}
        <button type="submit" disabled={disabled} className={styles.primary}>
          {t(busy ? "signup.submit.busy" : "signup.submit.done")}
        </button>
      </form>
    </AuthPanel>
  );
}
