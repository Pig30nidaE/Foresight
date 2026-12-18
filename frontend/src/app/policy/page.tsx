import type { Metadata } from "next";
import PolicyDocument from "./PolicyDocument";

export const metadata: Metadata = { title: "이용약관 및 개인정보처리방침" };

export default async function PolicyPage({ searchParams }: {
  searchParams: Promise<{ tab?: string | string[] }>;
}) {
  const { tab } = await searchParams;
  return <PolicyDocument tab={tab === "privacy" ? "privacy" : "terms"} />;
}
