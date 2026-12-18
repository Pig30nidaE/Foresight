import { test } from "node:test";
import assert from "node:assert/strict";
import { readAdminBody } from "./requestBody.ts";

const request = (body, headers = {}) => new Request("http://console.localhost/", {
  body, method: "POST", duplex: "half", headers: { "content-type": "application/json; charset=UTF-8", ...headers },
});

test("a split multibyte character fits exactly at the byte limit", async () => {
  const text = '{"note":"대국"}';
  const bytes = new TextEncoder().encode(text);
  const body = new ReadableStream({ start(controller) {
    for (const b of bytes) controller.enqueue(Uint8Array.of(b));
    controller.close();
  } });
  assert.deepEqual(await readAdminBody(request(body), bytes.length), { text });
  assert.equal((await readAdminBody(request(bytes), bytes.length - 1)).status, 413);
});

test("rejects a declared oversize before waiting for data, and cancels a chunked oversize before EOF", async () => {
  const unstarted = request(new ReadableStream(), { "content-length": "5" });
  assert.equal((await readAdminBody(unstarted, 4)).status, 413);
  let cancelled = false;
  const chunked = new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(4)); controller.enqueue(Uint8Array.of(32)); },
    cancel() { cancelled = true; },
  });
  const result = await readAdminBody(request(chunked), 4);
  assert.equal(result.status, 413);
  assert.equal(cancelled, true);
});

test("does not pass a partial request or a truncated UTF-8 character to the admin API", async () => {
  const interrupted = new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode("{}")); },
    pull(controller) { controller.error(new Error("disconnected")); },
  });
  for (const body of [interrupted, Uint8Array.of(0xea, 0xb5)]) {
    assert.equal((await readAdminBody(request(body), 512)).status, 400);
  }
  assert.equal((await readAdminBody(request("{}", { "content-type": "text/plain" }), 512)).status, 415);
});
