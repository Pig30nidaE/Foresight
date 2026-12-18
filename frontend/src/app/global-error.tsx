"use client";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <html lang="ko">
    <body style={{ margin: 0, fontFamily: "system-ui, sans-serif" }}>
      <main style={{ textAlign: "center", padding: "35vh 1rem 1rem" }}>
        <h1 style={{ fontSize: "1.5rem" }}>화면을 불러올 수 없습니다</h1>
        {error.digest && <p><code>{error.digest}</code></p>}
        <button type="button" onClick={reset} style={{ padding: ".65rem 1rem" }}>다시 시도 / Retry</button>
      </main>
    </body>
  </html>;
}
