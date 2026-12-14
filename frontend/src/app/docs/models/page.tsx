import type { Metadata } from "next";
import { docs } from "../navigation";
import ModelExplorer from "./ModelExplorer";

export const metadata: Metadata = {
  title: docs["/models"].title,
  description: docs["/models"].description,
  alternates: { canonical: "/models" },
};

export default function ModelsPage() {
  return <ModelExplorer />;
}
