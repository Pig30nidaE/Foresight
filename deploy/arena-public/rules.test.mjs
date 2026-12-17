import assert from "node:assert/strict";
import test from "node:test";
import { route } from "./rules.mjs";

test("watching works", () => {
  for (const [url, target] of [["/", "home"], ["/arena/live?match=x", "web"], ["/arena/league?_rsc=1", "web"], ["/docs/rules", "web"],
    ["/_next/static/chunks/a%5Bb%5D.js", "web"], ["/arena/brands/qwen.png", "web"], ["/api/v1/arena/config", "api"],
    ["/api/v1/arena/matches/95764e5c-ee89-4f9f-8def-5a89605f5bb4/stream?after=0", "api"], ["/api/v1/arena/leagues/latest", "api"],
    ["/api/v1/arena/records/baze-qwen4-max", "api"]]) assert.equal(route("GET", url), target, url);
});

test("everything else is refused", () => {
  for (const url of ["/admin", "/api/arena-admin/models", "/api/v1/arena/admin/models", "/api/v1/arena/models/../admin/models",
    "/api/v1/arena/models/%2e%2e/admin/models", "/api/v1//arena/admin/models", "/api/v1/forum/posts", "/api/v1/arena", "/api/backend-jwt",
    "/api/auth/signin", "/login", "/health", "/_next/image?url=x", "http://backend:8000/api/v1/arena/admin/models"])
    assert.equal(route("GET", url), null, url);
  for (const method of ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
    assert.equal(route(method, "/api/v1/arena/matches"), null, method);
});
