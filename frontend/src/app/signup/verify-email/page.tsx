"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { AuthPanel } from "@/shared/components/signup/AuthPanel";
import { SIGN_IN_URL } from "@/shared/components/signup/signupAccount";
import styles from "@/shared/components/signup/auth.module.css";

export default function SignupVerifyEmailPage() {
  const router = useRouter();
  const { status } = useSession();
  const { language } = useSettings();
  const korean = language === "ko";

  useEffect(() => {
    if (status === "unauthenticated") router.replace(SIGN_IN_URL);
    if (status !== "authenticated") return;
    const timer = window.setTimeout(() => router.replace("/signup"), 1200);
    return () => window.clearTimeout(timer);
  }, [status, router]);

  return (
    <AuthPanel title={korean ? "회원가입 절차 변경" : "Sign-up has changed"}>
      <p className={styles.description}>
        {korean
          ? "이제 소셜 로그인 후 추가 이메일 인증 없이 회원가입을 마칠 수 있습니다."
          : "You can now sign up directly after OAuth login without a second email verification."}
      </p>
      {status === "authenticated" && (
        <p className={styles.status} role="status">{korean ? "회원가입 화면으로 이동 중…" : "Redirecting to sign-up…"}</p>
      )}
    </AuthPanel>
  );
}
