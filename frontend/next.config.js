/** @type {import('next').NextConfig} */
/**
 * 단일 설정 파일 (next.config.js 가 next.config.ts 보다 우선 로드됨).
 * layout/apiBaseUrl 과 동일한 API 베이스 우선순위.
 */
const publicApiBase =
  process.env.FORESIGHT_API_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  process.env.NEXT_PUBLIC_API ||
  "http://localhost:8000/api/v1";

// Local Compose needs a container-reachable API URL for same-origin rewrites.
const apiProxyBase = process.env.FORESIGHT_INTERNAL_API_URL || publicApiBase;

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: false,
  // A 10 MiB board photo also needs its multipart boundary and file headers.
  experimental: { proxyClientMaxBodySize: "11mb" },
  allowedDevOrigins: ["arena.localhost", "docs.localhost", "console.localhost"],
  // frontend/Dockerfile — .next/standalone 복사
  output: "standalone",
  turbopack: {
    rules: {
      "*.svg": {
        loaders: ["@svgr/webpack"],
        as: "*.js",
      },
    },
  },
  async rewrites() {
    const arenaHost = [{ type: "host", value: "(?:arena\\.fsight\\.app|arena\\.localhost)" }];
    const docsHost = [{ type: "host", value: "(?:docs\\.fsight\\.app|docs\\.localhost)" }];
    const adminHost = [{ type: "host", value: "console\\.localhost" }];
    return {
      beforeFiles: [
        { source: "/", has: arenaHost, destination: "/arena" },
        { source: "/:page(live|schedule|leaderboard|compare)", has: arenaHost, destination: "/arena/:page" },
        { source: "/", has: docsHost, destination: "/docs" },
        { source: "/:page(guide|models|rules|api|privacy)", has: docsHost, destination: "/docs/:page" },
        { source: "/", has: adminHost, destination: "/admin" },
      ],
      afterFiles: [
        { source: "/api/v1/:path*", destination: `${apiProxyBase}/:path*` },
      ],
      fallback: [],
    };
  },
  /** 유저 검색 허브 제거 — `/profile`만 북마크로 열리면 홈으로 보냄 (`/profile/[id]`는 유지). */
  async redirects() {
    return [{ source: "/profile", destination: "/", permanent: false }];
  },
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "images.chesscomfiles.com" },
      { protocol: "https", hostname: "lichess1.org" },
      { protocol: "https", hostname: "*.blob.core.windows.net" },
    ],
  },
};

module.exports = nextConfig;
