import { isAxiosError } from "axios";
import { getMeProfile } from "@/features/user-profile/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";

export const SIGN_IN_URL = "/api/auth/signin?callbackUrl=%2Fpost-login";

export type SignupAccount = {
  signup_completed: boolean;
  email_conflict?: boolean;
  masked_conflict_email?: string | null;
};

type ConflictDetail = { code?: string; masked_email?: string };

export async function getSignupAccount(): Promise<SignupAccount | null> {
  const token = await getBackendJwt();
  if (!token) return null;
  try {
    return await getMeProfile(token);
  } catch (error) {
    // A conflict can also prevent creation of the OAuth user before /me runs.
    const detail = isAxiosError<{ detail?: ConflictDetail }>(error) ? error.response?.data?.detail : null;
    if (detail?.code !== "EMAIL_CONFLICT") throw error;
    return { signup_completed: false, email_conflict: true, masked_conflict_email: detail.masked_email };
  }
}
