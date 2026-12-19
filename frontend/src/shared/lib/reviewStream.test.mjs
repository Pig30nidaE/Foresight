import test from "node:test";
import assert from "node:assert/strict";
import { readReviewEvents } from "./reviewStream.ts";

test("SSE remains ordered across split UTF-8, CRLF, comments, and joined data fields", async () => {
  const data = ': keepalive\r\n\r\ndata:{"type":"queued"}\n\n: progress\r\nevent: message\r\ndata: {"type":"error",\r\ndata:"message":"수순 확인"}\r\n\r\n';
  const stream = new ReadableStream({ start(controller) {
    for (const byte of new TextEncoder().encode(data)) controller.enqueue(Uint8Array.of(byte));
    controller.close();
  } });
  assert.deepEqual(await Array.fromAsync(readReviewEvents(new Response(stream))), [
    { type: "queued" }, { type: "error", message: "수순 확인" },
  ]);
});

test("validation errors disclose only messages, not the submitted PGN or proof", async () => {
  const r = Response.json({ detail: [{ msg: "Invalid game", input: { pgn: "private", review_proof: "secret" } }] }, { status: 422 });
  assert.deepEqual(await Array.fromAsync(readReviewEvents(r)), [{ type: "error", message: "Invalid game" }]);
  const html = new Response("<html>proxy detail</html>", { status: 503 });
  const [event] = await Array.fromAsync(readReviewEvents(html));
  assert.match(event.message, /503/);
  assert.doesNotMatch(event.message, /proxy/);
});

test("broken JSON does not expose a private frame in the retry message", async () => {
  const response = new Response('data: {"type":"move","data":PRIVATE_POSITION}\n\n');
  await assert.rejects(Array.fromAsync(readReviewEvents(response)), error => {
    assert.doesNotMatch(error.message, /PRIVATE/);
    return true;
  });
  assert.equal(response.body.locked, false);
});

test("invalid UTF-8 cannot silently change a player name, even at EOF", async () => {
  for (const tail of ['"}\n\n', ""]) {
    const response = new Response(new Blob(['data: {"type":"init","white_player":"A', Uint8Array.of(0xe3), tail]));
    await assert.rejects(Array.fromAsync(readReviewEvents(response)), TypeError);
    assert.equal(response.body.locked, false);
  }
});

test("unsubscribing after a complete frame cancels unread work and releases the reader", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ start(controller) {
    controller.enqueue(new TextEncoder().encode('data: {"type":"queued"}\n\ndata: {"type":"complete"}'));
  }, cancel() { cancelled = true; } });
  for await (const event of readReviewEvents(new Response(stream))) {
    assert.equal(event.type, "queued");
    break;
  }
  assert.ok(cancelled);
  assert.equal(stream.locked, false);
});
