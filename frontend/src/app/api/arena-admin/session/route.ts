import type { NextRequest } from "next/server";
import { readAdminBody } from "@/features/arena/admin/requestBody";
import { adminJson, adminPasswordMatches, adminToken, checkAdminRequest, endAdminSession, startAdminSession } from "@/features/arena/admin/serverAuth";

export async function POST(request: NextRequest) {
  const rejection = checkAdminRequest(request);
  if (rejection) return rejection;
  // Enough for the 1,024-character password limit even with JSON escapes.
  const result = await readAdminBody(request, 8 * 1024);
  if ("status" in result) return adminJson({ detail: result.detail }, result.status);
  let password: unknown;
  try { password = JSON.parse(result.text)?.password; }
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
