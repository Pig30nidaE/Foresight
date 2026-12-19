"use client";

import { useSession } from "next-auth/react";
import { useMyProfile } from "@/features/user-profile/useMyProfile";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { useTranslation } from "@/shared/lib/i18n";

export function useCommunityAccount() {
  const { t } = useTranslation();
  const { status, data } = useSession();
  const authenticated = status === "authenticated";
  const identity = sessionUserKey(data) ?? status;
  async function requireToken() {
    if (!authenticated) throw new Error(t("forum.error.loginRequired"));
    const token = await getBackendJwt();
    if (!token) throw new Error(t("forum.error.backendJwt"));
    return token;
  }
  const account = useMyProfile();
  return { status, authenticated, identity, me: authenticated ? account.data : undefined, requireToken };
}
