import { isAxiosError } from "axios";
import type { QueryClient } from "@tanstack/react-query";
import type { MeProfile } from "@/features/user-profile/types";
import { myProfileKey } from "@/features/user-profile/useMyProfile";
import api from "@/shared/lib/api";
import { getMeProfile } from "@/features/user-profile/api";
import { isNetworkFailure } from "@/shared/lib/apiErrorDetail";
import { getBackendJwt } from "@/shared/lib/backendJwt";

export const SIGN_IN_URL = "/api/auth/signin?callbackUrl=%2Fpost-login";

export type SignupAccount = {
  signup_completed: boolean;
  email_conflict?: boolean;
  masked_conflict_email?: string | null;
};

type ConflictDetail = { code?: string; masked_email?: string };

export async function getSignupAccount(client: QueryClient, owner: string | null): Promise<SignupAccount | null> {
  const token = await getBackendJwt();
  if (!token) return null;
  try {
    // Join the navbar's in-flight read, but recheck a previous visit to the form.
    return await client.fetchQuery({
      queryKey: myProfileKey(owner), staleTime: 0, retry: false, queryFn: ({ signal }) => getMeProfile(token, signal),
    });
  } catch (error) {
    // A conflict can also prevent creation of the OAuth user before /me runs.
    const detail = isAxiosError<{ detail?: ConflictDetail }>(error) ? error.response?.data?.detail : null;
    if (detail?.code !== "EMAIL_CONFLICT") throw error;
    return { signup_completed: false, email_conflict: true, masked_conflict_email: detail.masked_email };
  }
}

export async function completeSignup(token: string, displayName: string, agreed: boolean) {
  try {
    const { data } = await api.post<MeProfile>(
      "/forum/signup",
      { display_name: displayName, agree_terms: agreed },
      { headers: { Authorization: `Bearer ${token}` } },
    );
    return data;
  } catch (error) {
    if (!isNetworkFailure(error)) throw error;
    // The commit may have succeeded before the connection dropped. Never resend consent.
    const profile = await getMeProfile(token);
    if (!profile.signup_completed) throw error;
    return profile;
  }
}
