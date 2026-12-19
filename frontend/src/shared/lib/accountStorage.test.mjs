import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { clearTransfers, loadTransfer, storeTransfer, transferStorageError } from "./accountStorage.ts";

const original = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
beforeEach(() => {
  const values = new Map();
  Object.defineProperty(globalThis, "sessionStorage", { configurable: true, value: {
    setItem: (key, value) => values.set(key, value), getItem: key => values.get(key) ?? null,
    removeItem: key => values.delete(key), get length() { return values.size; }, key: i => [...values.keys()][i],
  } });
});
afterEach(() => {
  if (original) Object.defineProperty(globalThis, "sessionStorage", original);
  else delete globalThis.sessionStorage;
});

const a = "lichess:1", b = "lichess:10";
const payload = { pgn: "1. e4 {private} *", ply: 1 };

test("a guest sign-in callback can be reloaded by its owner only", () => {
  const id = storeTransfer("resume", null, payload);
  assert.deepEqual(JSON.parse(loadTransfer("resume", a, id)), payload);
  assert.equal(loadTransfer("resume", b, id), null);
  assert.deepEqual(JSON.parse(loadTransfer("resume", a, id)), payload);
  const draft = storeTransfer("login", null, payload);
  assert.deepEqual(JSON.parse(loadTransfer("login", a, draft)), payload);
  assert.equal(loadTransfer("login", a, draft), null);
});

test("a quota failure while claiming a guest study keeps the original for retry", () => {
  const id = storeTransfer("resume", null, payload);
  const write = sessionStorage.setItem;
  sessionStorage.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };
  assert.throws(() => loadTransfer("resume", a, id), error => /full/.test(transferStorageError(error, false)));
  sessionStorage.setItem = write;
  assert.deepEqual(JSON.parse(loadTransfer("resume", a, id)), payload);
  assert.equal(loadTransfer("resume", b, id), null);
});

test("denied storage distinguishes permissions from capacity without hiding other failures", () => {
  Object.defineProperty(globalThis, "sessionStorage", {
    configurable: true, get() { throw new DOMException("blocked", "SecurityError"); },
  });
  assert.throws(() => storeTransfer("compose", a, payload), error => /허용/.test(transferStorageError(error, true)));
  assert.throws(() => transferStorageError(new TypeError("broken"), false), TypeError);
});

test("only the submitting account can consume a composer handoff, once", () => {
  const id = storeTransfer("compose", a, payload);
  assert.equal(loadTransfer("compose", b, id), null);
  assert.deepEqual(JSON.parse(loadTransfer("compose", a, id)), payload);
  assert.equal(loadTransfer("compose", a, id), null);
});

test("sign-out drops temporary boards without touching another user's or a pending login", () => {
  const old = storeTransfer("resume", a, payload), other = storeTransfer("resume", b, payload);
  const draft = storeTransfer("compose", a, payload), login = storeTransfer("resume", null, payload);
  clearTransfers(a);
  assert.equal(loadTransfer("resume", a, old), null);
  assert.equal(loadTransfer("compose", a, draft), null);
  assert.deepEqual(JSON.parse(loadTransfer("resume", b, other)), payload);
  assert.deepEqual(JSON.parse(loadTransfer("resume", b, login)), payload);
});
