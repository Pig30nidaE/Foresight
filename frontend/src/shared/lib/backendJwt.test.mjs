import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { backendSessionSignal, clearBackendJwtCache, getBackendJwt, refreshBackendJwt, setBackendJwtOwner } from "./backendJwt.ts";

const first = "lichess:one";
const second = "other:one";
const token = (sub, id, seconds = 300) => {
  const payload = { sub, name: "같은 이름", exp: Math.floor(Date.now() / 1000) + seconds, jti: id };
  return `header.${Buffer.from(JSON.stringify(payload)).toString("base64url")}.sig`;
};
const reply = value => Response.json({ access_token: value });

afterEach(() => setBackendJwtOwner(null));

test("parallel requests and delayed 401s reuse the same in-flight refresh", async t => {
  setBackendJwtOwner(first);
  const old = token(first, 1), fresh = token(first, 2);
  const tokens = [old, fresh];
  const stub = t.mock.method(globalThis, "fetch", async () => reply(tokens.shift()));
  assert.deepEqual(await Promise.all([getBackendJwt(), getBackendJwt()]), [old, old]);
  assert.deepEqual(await Promise.all([refreshBackendJwt(old), refreshBackendJwt(old)]), [fresh, fresh]);
  assert.equal(await refreshBackendJwt(old), fresh);
  assert.equal(stub.mock.callCount(), 2);
});

test("a late response is discarded even after signing back into the same account", async t => {
  const deferred = Promise.withResolvers();
  const old = token(first, 1), fresh = token(first, 2);
  const responses = [deferred.promise, reply(fresh)];
  t.mock.method(globalThis, "fetch", async () => responses.shift());
  setBackendJwtOwner(first);
  const early = getBackendJwt();
  setBackendJwtOwner(null);
  assert.equal(await getBackendJwt(), null);
  setBackendJwtOwner(first);
  assert.equal(await getBackendJwt(), fresh);
  deferred.resolve(reply(old));
  assert.equal(await early, null);
  assert.equal(await getBackendJwt(), fresh);
  clearBackendJwtCache();
  assert.equal(await refreshBackendJwt(fresh), null);
});

test("an unfinished upload may continue after token renewal but never after account changes", async t => {
  setBackendJwtOwner(first);
  const renewed = token(first, 2);
  const tokens = [token(first, 1), renewed];
  t.mock.method(globalThis, "fetch", async () => reply(tokens.shift()));
  const uploading = backendSessionSignal();
  const initial = await getBackendJwt();
  assert.equal(await refreshBackendJwt(initial), renewed);
  setBackendJwtOwner(first);
  assert.equal(uploading.aborted, false);
  setBackendJwtOwner(second);
  setBackendJwtOwner(first);
  assert.throws(() => uploading.throwIfAborted(), { name: "AbortError" });
  const resumed = backendSessionSignal();
  assert.equal(resumed.aborted, false);
  clearBackendJwtCache();
  assert.throws(() => resumed.throwIfAborted(), { name: "AbortError" });
});

test("a switched session cannot replay an old write or populate a mismatched cache", async t => {
  const a = token(first, 1), b = token(second, 1);
  const tokens = [a, b, b];
  t.mock.method(globalThis, "fetch", async () => reply(tokens.shift()));
  setBackendJwtOwner(first);
  assert.equal(await getBackendJwt(), a);
  assert.equal(await refreshBackendJwt(a), null);
  setBackendJwtOwner(second);
  assert.equal(await getBackendJwt(), b);
  assert.equal(await refreshBackendJwt(a), null);
  assert.equal(await getBackendJwt(), b);
});

test("failed and expired credentials do not poison later calls; near expiry refreshes early", async t => {
  const near = token(first, 3, 15), valid = token(first, 4);
  const responses = [new Response(null, { status: 401 }), reply("invalid"), reply(token(first, 2, -1)), reply(near), reply(valid), reply(valid)];
  t.mock.method(globalThis, "fetch", async () => responses.shift());
  setBackendJwtOwner(first);
  assert.equal(await getBackendJwt(), null);
  assert.equal(await getBackendJwt(), null);
  assert.equal(await getBackendJwt(), null);
  assert.equal(await getBackendJwt(), near);
  assert.equal(await getBackendJwt(), valid);
  assert.equal(await refreshBackendJwt(valid), null);
});
