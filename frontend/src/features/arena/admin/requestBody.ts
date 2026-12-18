type BodyResult = { text: string } | { status: 400 | 413 | 415; detail: string };
const tooLarge = { status: 413, detail: "요청이 너무 큽니다." } as const;
const invalid = { status: 400, detail: "잘못된 요청입니다." } as const;

export async function readAdminBody(request: Request, limit: number): Promise<BodyResult> {
  if (request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    return { status: 415, detail: "JSON 요청이 필요합니다." };
  }
  if (Number(request.headers.get("content-length")) > limit) return tooLarge;
  if (!request.body) return invalid;

  // Chunked uploads have no declared size. Count bytes before decoding, even
  // when a Unicode character spans chunks, and stop at the first excess byte.
  let text = "";
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const reader = request.body.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return { text: text + decoder.decode() };
      limit -= value.byteLength;
      if (limit < 0) {
        await reader.cancel();
        return tooLarge;
      }
      text += decoder.decode(value, { stream: true });
    }
  } catch {
    return invalid;
  } finally {
    reader.releaseLock();
  }
}
