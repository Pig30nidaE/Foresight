import type { Metadata } from "next";
import RulesArticle from "./RulesArticle";

export const metadata: Metadata = {
  title: "대국 규칙",
  alternates: { canonical: "/rules" },
};

export default function RulesPage() {
  return <RulesArticle />;
}
