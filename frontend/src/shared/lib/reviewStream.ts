import type { AnalysisSSEEvent } from "@/shared/types";

async function errorMessage(response: Response) {
  // FastAPI validation errors can echo the request (PGN and proof) in `input`.
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.flatMap(entry => typeof entry?.msg === "string" ? [entry.msg] : []);
    if (messages.length) return messages.join(", ");
  }
  return `Review failed (HTTP ${response.status})`;
}

function parseFrame(data: string): AnalysisSSEEvent {
  try {
    return JSON.parse(data);
  } catch {
    // SyntaxError.message may contain a fragment of the private review.
    throw new Error("Invalid review response");
  }
}

export async function* readReviewEvents(response: Response): AsyncGenerator<AnalysisSSEEvent> {
  if (!response.ok) {
    yield { type: "error", message: await errorMessage(response) };
    return;
  }
  if (!response.body) throw new Error("Missing review response");
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        decoder.decode(); // Reject a truncated final UTF-8 sequence.
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop()!;
      for (const frame of frames) {
        const data = frame.includes("\n")
          ? frame.split(/\r?\n/).filter(line => line.startsWith("data:")).map(line => line.slice(5)).join("\n")
          : frame.startsWith("data:") ? frame.slice(5) : "";
        if (data) yield parseFrame(data);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
