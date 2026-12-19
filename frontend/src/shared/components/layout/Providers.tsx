"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SessionProvider, useSession } from "next-auth/react";
import { useSelectedLayoutSegment } from "next/navigation";
import { useLayoutEffect, useRef, useState } from "react";
import { SettingsProvider } from "../settings/SettingsContext";
import { setApiRuntimeBaseUrl } from "@/shared/lib/api";
import { retryApiRead } from "@/shared/lib/apiErrorDetail";
import { AnalysisQueueProvider, disposeAnalysisQueueForUserKey } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { WithdrawalBoundary } from "@/features/user-profile/WithdrawalBoundary";
import { setBackendJwtOwner } from "@/shared/lib/backendJwt";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";

export default function Providers({
  children,
  apiBaseUrl,
  adminHost,
}: {
  children: React.ReactNode;
  adminHost: boolean;
  /** 서버(layout)에서 읽은 API 베이스 — 클라이언트 번들의 localhost fallback 을 덮어씀 */
  apiBaseUrl: string;
}) {
  if (typeof window !== "undefined") {
    setApiRuntimeBaseUrl(apiBaseUrl);
  }

  if (adminHost) return <Queries>{children}</Queries>;
  return <SessionProvider><AccountScope>{children}</AccountScope></SessionProvider>;
}

function AccountScope({ children }: { children: React.ReactNode }) {
  const { data, status } = useSession();
  const segment = useSelectedLayoutSegment();
  const publicSite = segment === "arena" || segment === "docs";
  const userKey = status === "authenticated" ? sessionUserKey(data) : null;
  // No account owns the loading tree yet. Let the first resolved session
  // inherit public inputs and queries, but remount on every later owner change.
  const [initialOwner, setInitialOwner] = useState<string | null>();
  if (initialOwner === undefined && status !== "loading") setInitialOwner(userKey);
  const scope = initialOwner === undefined || initialOwner === userKey ? "initial" : userKey ?? "guest";
  const previous = useRef<string | null>(null);
  useLayoutEffect(() => {
    setBackendJwtOwner(userKey);
    if (previous.current && previous.current !== userKey) disposeAnalysisQueueForUserKey(previous.current);
    previous.current = userKey;
  }, [userKey]);

  // Keep the account cache and its queue together across local site navigation.
  // Public queries and live streams must not restart when the session resolves.
  return (
    <SettingsProvider>
      <Queries key={scope}>
        <WithdrawalBoundary>
          <AnalysisQueueProvider userKey={userKey}>{publicSite ? null : children}</AnalysisQueueProvider>
        </WithdrawalBoundary>
      </Queries>
      {publicSite && <Queries>{children}</Queries>}
    </SettingsProvider>
  );
}

function Queries({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          // Do not queue consent or edits for reconnect. Release detached form
          // data promptly, without polling still-pending mutations at 0 ms.
          mutations: { networkMode: "always", gcTime: 1_000 },
          queries: {
            staleTime: 60 * 1000, // 1분
            gcTime: 30 * 60 * 1000, // 30분간 비활성 캐시 유지 (탭 전환 시 데이터 보존)
            retry: retryApiRead,
          },
        },
      })
  );

  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}
