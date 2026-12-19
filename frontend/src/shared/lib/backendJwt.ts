type Credential = { token: string; expiresAt: number };

let owner: string | null = null;
let cached: Credential | null = null;
let pending: Promise<string | null> | null = null;
let session: AbortController | null = null;

// A token refresh keeps the same session. Signing out and back in does not.
export function backendSessionSignal() {
  return (session ??= new AbortController()).signal;
}

// The API verifies the signature. Here the subject only prevents client-side
// cache reuse and 401 retries across a change of signed-in account.
function claims(token: string) {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const binary = atob(parts[1].replace(/-/g, "+").replace(/_/g, "/"));
    const bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
    const { sub, exp } = JSON.parse(new TextDecoder().decode(bytes));
    return typeof sub === "string" && Number.isSafeInteger(exp) ? { sub, expiresAt: exp * 1000 } : null;
  } catch {
    return null;
  }
}

export function clearBackendJwtCache() {
  cached = null;
  pending = null;
  session?.abort();
  session = null;
}

export function setBackendJwtOwner(subject: string | null) {
  if (subject === owner) return;
  clearBackendJwtCache();
  owner = subject;
}

async function issue(): Promise<Credential | null> {
  try {
    const response = await fetch("/api/backend-jwt", { credentials: "include", cache: "no-store" });
    if (!response.ok) return null;
    const data = await response.json();
    const token = data.access_token ?? data.token;
    const payload = typeof token === "string" ? claims(token) : null;
    if (!payload || payload.sub !== owner || payload.expiresAt <= Date.now()) return null;
    return { token, expiresAt: payload.expiresAt };
  } catch {
    return null;
  }
}

export async function getBackendJwt(): Promise<string | null> {
  if (!owner) return null;
  if (cached && Date.now() < cached.expiresAt - 30_000) return cached.token;
  if (pending) return pending;
  const request = issue().then(credential => {
    if (pending !== request) return null;
    pending = null;
    cached = credential;
    return credential?.token ?? null;
  });
  pending = request;
  return request;
}

export async function refreshBackendJwt(rejected: string): Promise<string | null> {
  if (!owner || claims(rejected)?.sub !== owner || (!cached && !pending)) return null;
  if (cached?.token === rejected) cached = null;
  const replacement = await getBackendJwt();
  return replacement === rejected ? null : replacement;
}
