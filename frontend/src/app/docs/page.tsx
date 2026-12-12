import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { DOCS_HOST_HEADER } from "@/shared/lib/siteRoutes";

export default async function DocsHome() {
  redirect((await headers()).get(DOCS_HOST_HEADER) === "1" ? "/models" : "/docs/models");
}
