import { cookies, headers } from "next/headers";
import { notFound } from "next/navigation";
import { ADMIN_COOKIE, adminHostAllowed, adminSessionExpiry, adminToken } from "@/features/arena/admin/serverAuth";
import { siteBaseForHost } from "@/shared/lib/siteRoutes";
import AdminConsole from "./AdminConsole";
import AdminLogin from "./AdminLogin";

export default async function AdminPage() {
  const host = (await headers()).get("host");
  if (!adminHostAllowed(host)) notFound();
  const configured = adminToken() !== null;
  const expiresAt = await adminSessionExpiry((await cookies()).get(ADMIN_COOKIE)?.value);
  const port = host?.match(/:(\d+)$/)?.[1];
  const newMatchHref = `http://localhost${port ? `:${port}` : ""}/arena/live?setup=1`;
  return expiresAt
    ? <AdminConsole expiresAt={expiresAt} arenaBase={siteBaseForHost(host, "arena")} newMatchHref={newMatchHref} />
    : <AdminLogin configured={configured} />;
}
