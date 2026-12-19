import type { Metadata } from "next";
import { signInProviderIds } from "@/auth";
import SignInArt from "./SignInArt";
import SignInPanel from "./SignInPanel";

export const metadata: Metadata = {
  title: "로그인",
  robots: { index: false, follow: false },
};

export default async function SignInPage({ searchParams }: {
  searchParams: Promise<{ callbackUrl?: string | string[]; error?: string | string[] }>;
}) {
  const { callbackUrl, error } = await searchParams;
  return (
    <SignInPanel
      enabledProviders={signInProviderIds}
      callbackUrl={typeof callbackUrl === "string" && callbackUrl ? callbackUrl : "/post-login"}
      error={typeof error === "string" ? error : undefined}
    >
      <SignInArt />
    </SignInPanel>
  );
}
