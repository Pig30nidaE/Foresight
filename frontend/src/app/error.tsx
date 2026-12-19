"use client";

import Recovery from "@/shared/components/layout/Recovery";

export default function RootErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <Recovery digest={error.digest} retry={reset} />;
}
