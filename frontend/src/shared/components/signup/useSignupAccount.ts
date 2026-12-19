"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { useQueryClient } from "@tanstack/react-query";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { getSignupAccount, type SignupAccount } from "./signupAccount";

export function useSignupAccount(signedOutPath: string) {
  const router = useRouter();
  const { status, data: session } = useSession();
  const owner = sessionUserKey(session);
  const client = useQueryClient();
  const [check, setCheck] = useState<{ account?: SignupAccount | null; failed?: boolean }>({});

  useEffect(() => {
    if (status === "unauthenticated") router.replace(signedOutPath);
    if (status !== "authenticated") return;
    let active = true;
    void getSignupAccount(client, owner).then((account) => {
      if (!active) return;
      if (account?.signup_completed) router.replace("/");
      else setCheck({ account });
    }, () => {
      // The signup endpoint rechecks the account; a failed preview need not block the form.
      if (active) setCheck({ failed: true });
    });
    return () => { active = false; };
  }, [client, owner, router, signedOutPath, status]);

  return { ...check, owner, authenticated: status === "authenticated" };
}
