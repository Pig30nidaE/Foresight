import test from "node:test";
import assert from "node:assert/strict";
import { AxiosError, AxiosHeaders, CanceledError, isAxiosError, isCancel } from "axios";
import { apiErrorDetail, isNetworkFailure, rejectApiError } from "./apiErrorDetail.ts";

function failedRequest() {
  const data = new FormData();
  data.append("file", new Blob(["private-image"]), "portrait.png");
  return {
    url: "/private/share-code",
    data,
    headers: new AxiosHeaders({ Authorization: "Bearer private-credential" }),
    params: { q: "private-search" },
  };
}

test("authentication errors retain the re-login action, not the upload or credentials", () => {
  const config = failedRequest();
  const request = new Request("https://example.invalid/upload", { method: "POST", body: config.data });
  const detail = { code: "RECENT_AUTH_REQUIRED", message: "Sign in again" };
  const response = { status: 401, data: { detail }, config, request };
  const error = new AxiosError("Request failed", "ERR_BAD_REQUEST", config, request, response);
  assert.throws(() => rejectApiError(error), caught => {
    assert.ok(isAxiosError(caught));
    assert.equal(caught.response.status, 401);
    assert.equal(caught.response.data.detail.code, detail.code);
    assert.equal(apiErrorDetail(caught), detail.message);
    assert.equal(isNetworkFailure(caught), false);
    assert.equal(caught.config, undefined);
    assert.equal(caught.request, undefined);
    assert.equal(caught.response.request, undefined);
    assert.equal(caught.response.config.data, undefined);
    assert.doesNotMatch(JSON.stringify([caught, caught.response.config]), /private-|share-code|portrait/);
    return true;
  });
});

test("an interrupted upload drops the transport but remains distinguishable from a cancellation", () => {
  const config = failedRequest();
  const request = new Request("https://example.invalid/upload");
  const error = AxiosError.from(new Error("connection lost"), "ERR_NETWORK", config, request);
  error.event = new CustomEvent("error", { detail: request });
  assert.throws(() => rejectApiError(error), caught => {
    assert.equal(caught.code, "ERR_NETWORK");
    assert.equal(isNetworkFailure(caught), true);
    assert.equal(caught.cause, undefined);
    assert.equal(caught.event, undefined);
    assert.equal(caught.request, undefined);
    assert.equal(caught.config, undefined);
    assert.equal(isCancel(caught), false);
    return true;
  });
  assert.throws(() => rejectApiError(new CanceledError("cancelled", config, request)), caught =>
    isCancel(caught) && !isNetworkFailure(caught) && !caught.config && !caught.request);
  for (const code of ["ECONNABORTED", "ETIMEDOUT"]) {
    assert.equal(isNetworkFailure(new AxiosError("timeout", code)), true);
  }
});
