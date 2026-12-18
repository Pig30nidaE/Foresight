"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { useQueryClient } from "@tanstack/react-query";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { AuthPanel } from "@/shared/components/signup/AuthPanel";
import { getSignupAccount } from "@/shared/components/signup/signupAccount";
import styles from "@/shared/components/signup/auth.module.css";
import { useTranslation } from "@/shared/lib/i18n";

type Message = "postLogin.checking" | "postLogin.needConsent" | "postLogin.failed";

export default function PostLoginPage() {
  const router = useRouter();
  const { status, data: session } = useSession();
  const owner = sessionUserKey(session);
  const client = useQueryClient();
  const { t } = useTranslation();
  const [message, setMessage] = useState<Message>("postLogin.checking");

  useEffect(() => {
    if (status === "unauthenticated") router.replace("/");
    if (status !== "authenticated") return;
    let active = true;
    void getSignupAccount(client, owner).then((account) => {
      if (!active) return;
      if (!account || account.signup_completed) {
        router.replace("/");
      } else if (account.email_conflict) {
        router.replace("/signup/consent?code=email_conflict");
      } else {
        setMessage("postLogin.needConsent");
        router.replace("/signup/consent");
      }
    }, () => {
      if (active) setMessage("postLogin.failed");
    });
    return () => { active = false; };
  }, [client, owner, router, status]);

  const failed = message === "postLogin.failed";
  return (
    <AuthPanel title={t("postLogin.title")}>
      <p className={failed ? styles.error : styles.description} role={failed ? "alert" : "status"}>{t(message)}</p>
      {failed && (
        <div className={styles.actions}>
          <Link className={styles.secondary} href="/">{t("auth.error.backHome")}</Link>
        </div>
      )}
    </AuthPanel>
  );
}
