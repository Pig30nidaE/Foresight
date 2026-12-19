"use client";

import { useQueryClient } from "@tanstack/react-query";
import { signOut } from "next-auth/react";
import { createContext, useEffect, useState, type ReactNode } from "react";
import { setBackendJwtOwner } from "@/shared/lib/backendJwt";
import { useTranslation } from "@/shared/lib/i18n";

export const WithdrawalComplete = createContext<(() => void) | null>(null);

// Mounted inside the account key: a late completion cannot sign out a new user.
export function WithdrawalBoundary({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const { t } = useTranslation();
  const [phase, setPhase] = useState<"active" | "closing" | "retry">("active");

  useEffect(() => {
    if (phase !== "closing") return;
    setBackendJwtOwner(null);
    client.clear();
    void signOut({ redirectTo: "/" }).catch(() => setPhase("retry"));
  }, [client, phase]);

  if (phase === "active") return <WithdrawalComplete.Provider value={() => setPhase("closing")}>{children}</WithdrawalComplete.Provider>;
  if (phase === "closing") return <p role="status" className="p-6">{t("mypage.withdraw.processing")}</p>;
  return (
    <main className="mx-auto max-w-xl space-y-4 p-6">
      <p role="alert">{t("mypage.withdraw.signOutFailed")}</p>
      <button type="button" className="font-bold underline" onClick={() => setPhase("closing")}>{t("nav.signOut")}</button>
    </main>
  );
}
