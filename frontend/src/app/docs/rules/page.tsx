import type { Metadata } from "next";
import { docs } from "../navigation";
import RulesArticle from "./RulesArticle";

export const metadata: Metadata = {
  title: docs["/rules"].title,
  description: docs["/rules"].description,
  alternates: { canonical: "/rules" },
};

export default function RulesPage() {
  return <RulesArticle />;
}
