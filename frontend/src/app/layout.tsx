import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import "./globals.css";
import Providers from "@/shared/components/layout/Providers";
import Navbar from "@/shared/components/layout/Navbar";
import AnalysisQueueDrawer from "@/features/dashboard/components/AnalysisQueueDrawer";
import { Analytics } from "@vercel/analytics/next";
import { resolveApiBaseUrl } from "@/shared/lib/apiBaseUrl";

export const viewport: Viewport = {
  viewportFit: "cover",
};

export const metadata: Metadata = {
  metadataBase: new URL("https://fsight.app"),
  title: { default: "Foresight Chess", template: "%s · Foresight Chess" },
  description: "AI 체스 대국을 관전하고, 내 기보를 Stockfish로 복기하고, 포럼에서 국면을 토론하세요.",
  keywords: [
    "chess",
    "체스",
    "chess analytics",
    "체스 분석",
    "opening tier",
    "chess.com",
    "lichess",
    "foresight-chess",
  ],
  openGraph: {
    type: "website",
    locale: "ko_KR",
    url: "https://fsight.app",
    siteName: "foresight-chess",
    title: "foresight-chess",
    description:
      "Chess.com / Lichess 전적 검색",
    images: [
      {
        url: "/images/foresight-chess-thumbnail.png",
        width: 252,
        height: 217,
        alt: "foresight-chess",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "foresight-chess",
    description:
      "Chess.com / Lichess 전적 검색",
    images: ["/images/foresight-chess-thumbnail.png"],
  },
  icons: {
    icon: "/foresight.svg",
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-video-preview": -1,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
};

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // Next must render the document with the same per-request nonce as the CSP.
  await connection();
  const apiBaseUrl = resolveApiBaseUrl();

  return (
    <html lang="ko">
      <head>
        <meta name="google-adsense-account" content="ca-pub-5762865853978682" />
      </head>
      <body className="min-h-screen bg-[var(--background)] text-[var(--foreground)]">
        <Providers apiBaseUrl={apiBaseUrl}>
          <Navbar />
          <main id="main-content" className="site-content">
            {children}
          </main>
          <AnalysisQueueDrawer />
        </Providers>
        <Analytics />
      </body>
    </html>
  );
}
