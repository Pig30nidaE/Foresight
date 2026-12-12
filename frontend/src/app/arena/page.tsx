import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { ARENA_HOST_HEADER } from "@/shared/lib/siteRoutes";
import ArenaHome from "./ArenaHome";

export default async function ArenaPage({ searchParams }: { searchParams: Promise<{ match?: string | string[] }> }) {
  const { match } = await searchParams;
  if (typeof match === "string" && match) {
    const prefix = (await headers()).get(ARENA_HOST_HEADER) === "1" ? "" : "/arena";
    redirect(`${prefix}/live?match=${encodeURIComponent(match)}`);
  }
  return <ArenaHome />;
}
