import type { NextRequest } from "next/server";
import { ADMIN_COOKIE, adminJson, adminToken, checkAdminRequest, verifyAdminSession } from "@/features/arena/admin/serverAuth";
import { resolveApiBaseUrl } from "@/shared/lib/apiBaseUrl";

type RouteContext = { params: Promise<{ path: string[] }> };
const modelId = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// Explicit resource allowlist: never forward an arbitrary path or method with
// the server credential, especially not the paid match or study endpoints.
// Leagues are the one paid resource here: the operator starts them on purpose.
function endpointFor(method: string, path: string[]): string | null {
  if (path.length === 1) {
    if (path[0] === "models" && (method === "POST" || method === "GET")) return "models";
    if (path[0] === "providers" && method === "GET") return "providers";
    if (path[0] === "usage" && method === "GET") return "usage";
    if (path[0] === "matches" && method === "GET") return "matches";
    if (path[0] === "schedules" && (method === "GET" || method === "POST")) return "schedules";
    if (path[0] === "openings" && method === "GET") return "openings";
    if (path[0] === "leagues" && (method === "GET" || method === "POST")) return "leagues";
    if (path[0] === "rules" && (method === "PUT" || method === "GET")) return "rules";
  } else if (path.length === 2 && method === "PUT") {
    if (path[0] === "models" && modelId.test(path[1])) return `models/${encodeURIComponent(path[1])}`;
    if (path[0] === "schedules" && uuid.test(path[1])) return `schedules/${path[1]}`;
    if (path[0] === "leagues" && uuid.test(path[1])) return `leagues/${path[1]}`;
    if (path[0] === "credits" && /^[a-z]{1,32}$/.test(path[1])) return `credits/${path[1]}`;
  } else if (path.length === 3 && method === "GET" && path[0] === "providers" && /^(openai|anthropic|google|groq|nvidia|vercel|cerebras|lg|baze|vertex|meta|upstage|ollama)$/.test(path[1]) && path[2] === "models") {
    return `providers/${path[1]}/models`;
  } else if (path.length === 3 && method === "POST" && path[0] === "matches" && uuid.test(path[1]) && path[2] === "cancel") {
    return `matches/${path[1]}/cancel`;
  } else if (path.length === 3 && method === "PUT" && path[0] === "leagues" && uuid.test(path[1]) && path[2] === "status") {
    return `leagues/${path[1]}/status`;
  } else if (path.length === 5 && method === "POST" && path[0] === "leagues" && uuid.test(path[1]) && path[2] === "matches" && uuid.test(path[3]) && (path[4] === "resume" || path[4] === "replay")) {
    return `leagues/${path[1]}/matches/${path[3]}/${path[4]}`;
  } else if (path.length === 3 && method === "PUT" && path[0] === "models" && modelId.test(path[1]) && (path[2] === "runtime" || path[2] === "activation")) {
    return `models/${encodeURIComponent(path[1])}/${path[2]}`;
  }
  return null;
}

async function forward(request: NextRequest, context: RouteContext) {
  const rejection = checkAdminRequest(request);
  if (rejection) return rejection;
  if (!await verifyAdminSession(request.cookies.get(ADMIN_COOKIE)?.value)) return adminJson({ detail: "관리자 로그인이 필요합니다." }, 401);
  const endpoint = endpointFor(request.method, (await context.params).path);
  if (!endpoint) return adminJson({ detail: "Not found" }, 404);

  let body: string | undefined;
  if (request.method !== "GET") {
    if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") return adminJson({ detail: "JSON 요청이 필요합니다." }, 415);
    body = await request.text();
    if (Buffer.byteLength(body, "utf8") > 4 * 1024 * 1024) return adminJson({ detail: "요청이 너무 큽니다." }, 413);
  }
  const base = (process.env.FORESIGHT_INTERNAL_API_URL || resolveApiBaseUrl()).replace(/\/+$/, "");
  try {
    const url = new URL(`${base}/arena/admin/${endpoint}`);
    if (request.method === "GET") {
      for (const key of ["status", "limit", "offset", "period"]) {
        const value = request.nextUrl.searchParams.get(key);
        if (value !== null) url.searchParams.set(key, value);
      }
    }
    const upstream = await fetch(url, {
      method: request.method,
      headers: { Authorization: `Bearer ${adminToken()}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body, cache: "no-store", redirect: "error", signal: request.signal,
    });
    if (upstream.status === 401) return adminJson({ detail: "백엔드 관리자 토큰 설정을 확인하세요." }, 502);
    return adminJson(await upstream.json(), upstream.status);
  } catch {
    return adminJson({ detail: "관리 API에 연결하지 못했습니다." }, 502);
  }
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
