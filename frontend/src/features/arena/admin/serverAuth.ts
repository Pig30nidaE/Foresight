import "server-only";

import { createHash, timingSafeEqual } from "node:crypto";
import { jwtVerify, SignJWT } from "jose";
import { NextResponse, type NextRequest } from "next/server";
import { isAdminHost } from "@/shared/lib/siteRoutes";

export const ADMIN_COOKIE = "foresight_arena_admin";
const SESSION_SECONDS = 8 * 60 * 60;
const ISSUER = "foresight-local-admin";
const SUBJECT = "arena-admin";
const encoder = new TextEncoder();

export function adminHostAllowed(host: string | null) {
  return process.env.NODE_ENV !== "production" && process.env.ARENA_LOCAL_ADMIN === "1" && isAdminHost(host);
}

export function adminToken(): string | null {
  const token = process.env.ARENA_ADMIN_TOKEN ?? "";
  return token.length >= 32 ? token : null;
}

export function adminPasswordMatches(password: string, token: string) {
  const digest = (value: string) => createHash("sha256").update(value).digest();
  return timingSafeEqual(digest(password), digest(token));
}

export async function adminSessionExpiry(value: string | undefined): Promise<number | null> {
  const token = adminToken();
  if (!token || !value) return null;
  try {
    const { payload } = await jwtVerify(value, encoder.encode(token), {
      algorithms: ["HS256"], issuer: ISSUER, audience: SUBJECT, subject: SUBJECT, requiredClaims: ["exp"],
    });
    return payload.exp ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

export async function startAdminSession(response: NextResponse, token: string) {
  const now = Math.floor(Date.now() / 1000);
  const value = await new SignJWT({}).setProtectedHeader({ alg: "HS256" }).setIssuer(ISSUER).setAudience(SUBJECT).setSubject(SUBJECT).setIssuedAt(now).setExpirationTime(now + SESSION_SECONDS).sign(encoder.encode(token));
  response.cookies.set(ADMIN_COOKIE, value, { httpOnly: true, sameSite: "strict", path: "/", maxAge: SESSION_SECONDS });
}

export function endAdminSession(response: NextResponse) {
  response.cookies.set(ADMIN_COOKIE, "", { httpOnly: true, sameSite: "strict", path: "/", maxAge: 0 });
}

export function adminJson(data: unknown, status = 200) {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", Vary: "Cookie" } });
}

export function checkAdminRequest(request: NextRequest): NextResponse | null {
  const host = request.headers.get("host");
  if (!adminHostAllowed(host)) return adminJson({ detail: "Not found" }, 404);
  // The temporary console only runs over loopback HTTP. All writes, including
  // login/logout, must originate from its own origin, not another local site.
  if (request.method !== "GET" && request.headers.get("origin") !== new URL(`http://${host}`).origin) {
    return adminJson({ detail: "관리자 사이트에서 요청해야 합니다." }, 403);
  }
  if (!adminToken()) return adminJson({ detail: "관리자 토큰이 설정되지 않았습니다." }, 503);
  return null;
}
