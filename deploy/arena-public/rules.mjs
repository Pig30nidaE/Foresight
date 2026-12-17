// What a visitor from the internet may read. Everything not listed here is refused.
const PAGE = /^\/(?:arena(?:\/(?:live|multi|league|schedule|leaderboard|records|compare))?|docs(?:\/(?:guide|models|rules|api|privacy))?)$/;
const ASSET = /^\/(?:_next\/static\/[\w./~%@+-]+|(?:arena|images)\/[\w./-]+\.(?:svg|webp|png|jpe?g)|foresight\.svg)$/;
const API = /^\/api\/v1\/arena\/(?:config|models|rules|schedules|records|leagues|matches|studies)(?:\/[\w.-]+){0,2}$/;

/** "web", "api", "home", "session" or null (refuse). */
export function route(method, url) {
  if (method !== "GET" && method !== "HEAD") return null;
  const path = url.split("?", 1)[0];
  if (path.includes("..") || path.includes("//") || /%(?:2e|2f|5c|00)/i.test(path) || path.includes("\\")) return null;
  if (path === "/") return "home";
  if (path === "/api/auth/session") return "session";
  if (API.test(path)) return "api";
  return PAGE.test(path) || ASSET.test(path) ? "web" : null;
}
