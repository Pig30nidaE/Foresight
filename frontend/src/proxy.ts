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
    "img-src 'self' data: https: blob:",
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
  // Rewrites may normalize Host to the internal target. Carry the original
  // routing decision in request headers, overriding any inbound values.
  requestHeaders.set(ARENA_HOST_HEADER, arenaHost ? "1" : "0");
  requestHeaders.set(DOCS_HOST_HEADER, docsHost ? "1" : "0");
  requestHeaders.set(ADMIN_HOST_HEADER, adminHost ? "1" : "0");
  requestHeaders.set(CHESS_HOST_HEADER, chessHost ? "1" : "0");
  const chessArenaPath = path === "/arena" ? "/" : path.slice("/arena".length);
  const prefixedDocsPath = path === "/docs" ? "/models" : path.slice("/docs".length);
  const docsPath = isArenaPath(path) && isDocsPage(chessArenaPath) ? chessArenaPath
    : arenaHost && isDocsPage(path) ? path
    : (chessHost || arenaHost || docsHost) && isDocsPath(path) && isDocsPage(prefixedDocsPath) ? prefixedDocsPath
    : null;
  let response: NextResponse;
  if (docsPath) {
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
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()");

  return response;
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml).*)", "/api/v1/arena/admin/:path*"],
};
