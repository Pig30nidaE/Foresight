import { NextRequest, NextResponse } from "next/server";
import { ADMIN_HOST_HEADER, ARENA_HOST_HEADER, ARENA_ORIGIN, CHESS_HOST_HEADER, DOCS_HOST_HEADER, arenaInternalPath, isAdminHost, isArenaHost, isArenaPath, isChessProductionHost, isDocsHost, isDocsPage, isDocsPath, siteBaseForHost } from "@/shared/lib/siteRoutes";

function resolveApiOrigin(): string | null {
  const base =
    process.env.FORESIGHT_API_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    process.env.NEXT_PUBLIC_API ||
    "http://localhost:8000/api/v1";

  try {
    return new URL(base).origin;
  } catch {
    return null;
  }
}

function buildCsp(nonce: string): string {
  const connectSrc = ["'self'", "https:", "wss:"];
  const apiOrigin = resolveApiOrigin();
  if (apiOrigin && !connectSrc.includes(apiOrigin)) {
    connectSrc.push(apiOrigin);
  }

  const imgSrc = ["'self'", "data:", "https:", "blob:"];
  // Local uploads may use either loopback alias for the configured API port.
  if (process.env.NODE_ENV !== "production" && apiOrigin) {
    const api = new URL(apiOrigin);
    if (api.protocol === "http:" && ["localhost", "127.0.0.1"].includes(api.hostname)) {
      imgSrc.push(`${api.origin}/uploads/`);
      api.hostname = api.hostname === "localhost" ? "127.0.0.1" : "localhost";
      imgSrc.push(`${api.origin}/uploads/`);
    }
  }

  const scriptSrc = ["'self'", `'nonce-${nonce}'`, "https://vercel.live"];
  const scriptSrcElem = ["'self'", `'nonce-${nonce}'`, "https://vercel.live"];
  if (process.env.NODE_ENV !== "production") {
    scriptSrc.push("'unsafe-inline'", "'unsafe-eval'");
    scriptSrcElem.push("'unsafe-inline'");
  }
  const fontSrc = ["'self'", "data:", "https://cdn.jsdelivr.net"];

  return [
    "default-src 'self'",
    `script-src ${scriptSrc.join(" ")}`,
    `script-src-elem ${scriptSrcElem.join(" ")}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src ${imgSrc.join(" ")}`,
    `connect-src ${connectSrc.join(" ")}`,
    `font-src ${fontSrc.join(" ")}`,
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join("; ");
}

export function proxy(request: NextRequest) {
  const path = request.nextUrl.pathname;
  // The generic public API rewrite must never expose admin backend routes.
  // Only the authenticated local admin gateway forwards those requests.
  if (path === "/api/v1/arena/admin" || path.startsWith("/api/v1/arena/admin/")) {
    return NextResponse.json({ detail: "Not found" }, { status: 404, headers: { "Cache-Control": "no-store" } });
  }
  const nonce = crypto.randomUUID().replace(/-/g, "");
  const csp = buildCsp(nonce);
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const host = request.headers.get("host");
  const arenaHost = isArenaHost(host);
  const docsHost = isDocsHost(host);
  const adminHost = isAdminHost(host);
  const chessHost = isChessProductionHost(host);
  // Keep public pages off the operator origin. Admin APIs enforce their own host and session checks.
  const adminPage = path === "/admin" || path.startsWith("/admin/");
  if ((!adminHost && adminPage) || (adminHost && path !== "/" && !adminPage
    && !path.startsWith("/_next/") && path !== "/foresight.svg" && !/^\/(?:arena|images)\/.+\.(?:svg|webp|png|jpe?g)$/.test(path))) {
    return new NextResponse(null, { status: 404, headers: { "Cache-Control": "no-store" } });
  }
  // Rewrites may normalize Host to the internal target. Carry the original
  // routing decision in request headers, overriding any inbound values.
  requestHeaders.set(ARENA_HOST_HEADER, arenaHost ? "1" : "0");
  requestHeaders.set(DOCS_HOST_HEADER, docsHost ? "1" : "0");
  requestHeaders.set(ADMIN_HOST_HEADER, adminHost ? "1" : "0");
  requestHeaders.set(CHESS_HOST_HEADER, chessHost ? "1" : "0");
  const chessArenaPath = path === "/arena" ? "/" : path.slice("/arena".length);
  // /docs is the introduction, but /arena and the Arena host's / stay on Arena.
  let docsPath: string | null = null;
  if (isDocsPath(path) && (chessHost || arenaHost || docsHost)) {
    docsPath = path.slice("/docs".length) || "/";
  } else if (path.startsWith("/arena/")) {
    docsPath = chessArenaPath;
  } else if (arenaHost && path !== "/") {
    docsPath = path;
  }
  let response: NextResponse;
  if (docsPath && isDocsPage(docsPath)) {
    const destination = new URL(`${siteBaseForHost(host, "docs")}${docsPath}`, request.url);
    destination.search = request.nextUrl.search;
    response = NextResponse.redirect(destination);
  } else if (chessHost && isArenaPath(path) && arenaInternalPath(chessArenaPath)) {
    const destination = new URL(chessArenaPath === "/" && request.nextUrl.searchParams.has("match") ? "/live" : chessArenaPath, ARENA_ORIGIN);
    destination.search = request.nextUrl.search;
    response = NextResponse.redirect(destination);
  } else {
    response = NextResponse.next({ request: { headers: requestHeaders } });
  }

  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  // Client-side navigation inherits the first document's policy. Do not
  // copy shared-draft keys or PGN query strings into same-origin requests.
  response.headers.set("Referrer-Policy", "strict-origin");
  response.headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()");

  return response;
}

export const config = {
  // /api is a Docs article; /api/* remains a separate route namespace.
  matcher: ["/((?!api/|_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml).*)", "/api/v1/arena/admin/:path*"],
};
