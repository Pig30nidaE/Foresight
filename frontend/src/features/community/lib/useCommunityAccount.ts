"use client";

import { useSession } from "next-auth/react";
import { useQuery } from "@tanstack/react-query";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { useTranslation } from "@/shared/lib/i18n";
import { getMeSummary } from "../api";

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
  const account = useQuery({
    queryKey: ["community", "account", identity],
    enabled: authenticated,
    queryFn: async () => getMeSummary(await requireToken()),
    staleTime: 60_000,
    gcTime: 0,
    retry: false,
  });
  return { status, authenticated, identity, me: authenticated ? account.data : undefined, requireToken };
}
