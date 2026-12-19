"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { getSignupAccount, type SignupAccount } from "./signupAccount";

export function useSignupAccount(signedOutPath: string) {
  const router = useRouter();
  const { status, data: session } = useSession();
  const [check, setCheck] = useState<{ account?: SignupAccount | null; failed?: boolean }>({});

  useEffect(() => {
    if (status === "unauthenticated") router.replace(signedOutPath);
    if (status !== "authenticated") return;
    let active = true;
    void getSignupAccount().then((account) => {
      if (!active) return;
      if (account?.signup_completed) router.replace("/");
      else setCheck({ account });
    }, () => {
      // The signup endpoint rechecks the account; a failed preview need not block the form.
      if (active) setCheck({ failed: true });
    });
    return () => { active = false; };
  }, [router, signedOutPath, status]);

  return { ...check, session };
}
