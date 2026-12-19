import { Suspense } from "react";
import Openings from "@/features/lab/openings/Openings";

export const metadata = { title: "Lab · Openings" };

export default function OpeningsPage() {
  return <Suspense><Openings /></Suspense>;
}
