import type { Metadata } from "next";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { adminHostAllowed } from "@/features/arena/admin/serverAuth";

export const metadata: Metadata = {
  title: { absolute: "Foresight Arena Admin" },
  robots: { index: false, follow: false },
};

export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  if (!adminHostAllowed((await headers()).get("host"))) notFound();
  return children;
}
