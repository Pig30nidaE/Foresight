import NextAuth from "next-auth";
import Discord from "next-auth/providers/discord";
import Google from "next-auth/providers/google";

import Lichess from "@/auth/providers/lichess";
import { getAuthSecret } from "@/auth/authSecret";

declare module "next-auth" {
  interface Session {
    provider?: string;
    providerAccountId?: string;
    authTime?: number;
  }
}

const providers = [];

if (process.env.AUTH_GOOGLE_ID && process.env.AUTH_GOOGLE_SECRET) {
  providers.push(
    Google({
      clientId: process.env.AUTH_GOOGLE_ID,
      clientSecret: process.env.AUTH_GOOGLE_SECRET,
      // OIDC 디스커버리에 authorization_response_iss_parameter_supported 가 켜져 있으면
      // oauth4webapi가 콜백 쿼리의 iss 를 요구하는데, Google 리다이렉트에는 보통 없어
      // CallbackRouteError("iss" missing)가 난다. 엔드포인트를 고정하면 디스커버리를
      // 거치지 않아 해당 검증을 피한다.
      issuer: "https://accounts.google.com",
      authorization: {
        url: "https://accounts.google.com/o/oauth2/v2/auth",
      },
      token: { url: "https://oauth2.googleapis.com/token" },
      userinfo: { url: "https://openidconnect.googleapis.com/v1/userinfo" },
    })
  );
}

if (process.env.AUTH_DISCORD_ID && process.env.AUTH_DISCORD_SECRET) {
  providers.push(
    Discord({
      clientId: process.env.AUTH_DISCORD_ID,
      clientSecret: process.env.AUTH_DISCORD_SECRET,
    })
  );
}

/** Lichess: PKCE 공개 클라이언트 — AUTH_LICHESS_ID 권장 (오타 AUTH_LICHES_ID도 임시 호환) */
const lichessClientId = process.env.AUTH_LICHESS_ID?.trim() || process.env.AUTH_LICHES_ID?.trim();
if (lichessClientId) {
  providers.push(
    Lichess({
      clientId: lichessClientId,
    })
  );
}

// Only the IDs, never the OAuth configuration, cross the sign-in page's server boundary.
export const signInProviderIds = providers.map(({ id }) => id);

/** 세션 쿠키 최대 수명(초). 기본 30분. */
const sessionMaxAgeSeconds = Math.max(
  300,
  Number.parseInt(process.env.AUTH_SESSION_MAX_AGE_SECONDS ?? "1800", 10) || 1800
);
/** 세션을 갱신하기 전 최소 간격(초). 기본 5분. */
const sessionUpdateAgeSeconds = Math.max(
  60,
  Number.parseInt(process.env.AUTH_SESSION_UPDATE_AGE_SECONDS ?? "300", 10) || 300
);

export const { handlers, auth, signIn, signOut } = NextAuth({
  secret: getAuthSecret(),
  providers,
  pages: {
    signIn: "/auth/signin",
    error: "/auth/error",
  },
  session: {
    strategy: "jwt",
    maxAge: sessionMaxAgeSeconds,
    updateAge: sessionUpdateAgeSeconds,
  },
  callbacks: {
    async redirect({ url, baseUrl }) {
      if (url.includes("/api/auth/callback/")) {
        return `${baseUrl}/post-login`;
      }
      if (url === baseUrl || url === `${baseUrl}/`) {
        return `${baseUrl}/post-login`;
      }
      if (url.startsWith("/")) {
        return `${baseUrl}${url}`;
      }
      try {
        const target = new URL(url);
        if (target.origin === baseUrl) return url;
      } catch {
        // ignore parsing failure
      }
      return baseUrl;
    },
    async jwt({ token, profile, account }) {
      if (account?.provider) {
        token.provider = account.provider;
        // Only an OAuth sign-in establishes recency, not a rolling session refresh.
        token.authTime = Math.floor(Date.now() / 1000);
      }
      if (account?.providerAccountId) {
        token.providerAccountId = account.providerAccountId;
      }
      if (profile && "email" in profile && profile.email) {
        token.email = profile.email as string;
      }
      return token;
    },
    async session({ session, token }) {
      if (typeof token.provider === "string") session.provider = token.provider;
      if (typeof token.providerAccountId === "string") session.providerAccountId = token.providerAccountId;
      if (typeof token.authTime === "number") session.authTime = token.authTime;
      if (session.user) {
        session.user.email = (token.email as string) ?? session.user.email;
      }
      return session;
    },
  },
});
