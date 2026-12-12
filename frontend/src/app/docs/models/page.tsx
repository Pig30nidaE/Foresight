import type { Metadata } from "next";
import ModelExplorer from "./ModelExplorer";

export const metadata: Metadata = {
  title: "참가 모델",
  alternates: { canonical: "/models" },
};

export default function ModelsPage() {
  return <ModelExplorer />;
}
