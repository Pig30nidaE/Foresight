import { Suspense } from "react";
import AnalysisPage from "@/features/lab/analysis/AnalysisPage";

export const metadata = { title: "Lab · Analysis" };

export default function Page() {
  return <Suspense><AnalysisPage /></Suspense>;
}
