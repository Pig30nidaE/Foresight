"use client";

import { useQuery } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { getMeProfile } from "./api";

export const myProfileKey = (user: string | null) => ["my-profile", user] as const;

export function useMyProfile() {
  const { data: session, status } = useSession();
  const user = sessionUserKey(session);
  return useQuery({
    queryKey: myProfileKey(user),
    enabled: status === "authenticated" && !!user,
    queryFn: async ({ signal }) => {
      const token = await getBackendJwt();
      if (!token) throw new Error("로그인이 필요합니다.");
      return getMeProfile(token, signal);
    },
  });
}
