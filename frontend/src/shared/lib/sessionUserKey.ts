import type { Session } from "next-auth";

/** A provider account can have no email, or share one with another identity. */
export function sessionUserKey(session: Session | null) {
  if (!session?.user) return null;
  if (session.provider && session.providerAccountId) return `${session.provider}:${session.providerAccountId}`;
  if (session.user.id) return `id:${session.user.id}`;
  if (session.user.email) return `email:${session.user.email}`;
  return null;
}
