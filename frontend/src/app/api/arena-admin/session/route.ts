import type { NextRequest } from "next/server";
import { adminJson, adminPasswordMatches, adminToken, checkAdminRequest, endAdminSession, startAdminSession } from "@/features/arena/admin/serverAuth";

export async function POST(request: NextRequest) {
  const rejection = checkAdminRequest(request);
  if (rejection) return rejection;
  if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") return adminJson({ detail: "JSON 요청이 필요합니다." }, 415);
  let password: unknown;
  try { password = (await request.json())?.password; }
  catch { return adminJson({ detail: "잘못된 요청입니다." }, 400); }
  const token = adminToken()!;
  if (typeof password !== "string" || password.length > 1024 || !adminPasswordMatches(password, token)) {
    return adminJson({ detail: "관리자 비밀번호가 일치하지 않습니다." }, 401);
  }
  const response = adminJson({ authenticated: true });
  await startAdminSession(response, token);
  return response;
}

export async function DELETE(request: NextRequest) {
  const rejection = checkAdminRequest(request);
  if (rejection) return rejection;
  const response = adminJson({ authenticated: false });
  endAdminSession(response);
  return response;
}
