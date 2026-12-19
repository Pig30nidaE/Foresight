import type { ReactNode } from "react";
import { LabNavigation } from "@/features/lab/LabNavigation";

export const metadata = { title: "Lab" };

export default function LabLayout({ children }: { children: ReactNode }) {
  return <><LabNavigation />{children}</>;
}
