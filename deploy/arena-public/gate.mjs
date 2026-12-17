// Read-only door between the Cloudflare tunnel and the local Arena.
import http from "node:http";
import { route } from "./rules.mjs";

const TARGETS = { web: { hostname: "web", port: 3000 }, api: { hostname: "backend", port: 8000 } };

http.createServer((request, response) => {
  const target = route(request.method, request.url);
  if (target === "home") return response.writeHead(302, { location: "/arena" }).end();
  if (target === "session") return response.writeHead(200, { "content-type": "application/json" }).end("null");
  if (!target) return response.writeHead(404, { "content-type": "text/plain" }).end("Not found");
  // Only harmless headers go through: no cookies, no credentials, no host or forwarding tricks.
  // The backend sees a non-loopback host, so it also refuses to start matches by itself.
  const headers = { host: target === "web" ? request.headers.host ?? "arena-public" : "arena-public" };
  for (const name of ["accept", "accept-language", "accept-encoding", "if-none-match", "last-event-id", "user-agent",
    "rsc", "next-router-state-tree", "next-router-prefetch", "next-router-segment-prefetch", "next-url"])
    if (request.headers[name]) headers[name] = request.headers[name];
  const upstream = http.request({ ...TARGETS[target], path: request.url, method: request.method, headers }, answer => {
    const sent = { ...answer.headers };
    delete sent["set-cookie"];
    sent["x-robots-tag"] = "noindex";
    response.writeHead(answer.statusCode, sent);
    answer.pipe(response);
  });
  upstream.on("error", () => response.headersSent ? response.destroy() : response.writeHead(502).end("Unavailable"));
  response.on("close", () => upstream.destroy());
  upstream.end();
}).listen(8020, "0.0.0.0");
