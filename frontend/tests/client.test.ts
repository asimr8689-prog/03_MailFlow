import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, createLiveApi, query, toApiError } from "../src/api/client";

function recorder(status = 200, body: unknown = {}) {
  const calls: { url: string; init: RequestInit }[] = [];
  const api = createLiveApi("http://localhost:8000/", "secret-key", async (url, init) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(body), { status });
  });
  return { api, calls };
}

test("sends the key as a header, never in the URL", async () => {
  const { api, calls } = recorder();
  await api.listEmails({ category: "invoice", needs_human: false, queue: "" }, 200, 0);
  assert.equal(calls[0]!.url, "http://localhost:8000/api/v1/emails?category=invoice&needs_human=false&limit=200&offset=0");
  assert.equal((calls[0]!.init.headers as Record<string, string>)["X-API-Key"], "secret-key");
});

test("request bodies use the API field names", async () => {
  const { api, calls } = recorder();
  await api.approveDraft("a/b", 3, true);
  assert.match(calls[0]!.url, /drafts\/a%2Fb\/approve$/);
  assert.deepEqual(JSON.parse(calls[0]!.init.body as string), { version: 3, acknowledge_warnings: true });
});

test("domain and validation errors are both readable", () => {
  assert.equal(toApiError(409, { error: "ConflictError", detail: "stale" }).code, "ConflictError");
  assert.equal(toApiError(422, { detail: [{ loc: ["body", "title"], msg: "too short" }] }).message, "title: too short");
  assert.equal(toApiError(500, null).message, "Request failed (HTTP 500)");
});

test("a failed send is attempted exactly once", async () => {
  let attempts = 0;
  const api = createLiveApi("http://x", "k", async () => { attempts++; throw new TypeError("reset"); });
  await assert.rejects(api.sendDraft("d"), (e: ApiError) => e.status === 0 && e.code === "NetworkError");
  assert.equal(attempts, 1);
});

test("non-JSON success is an error", async () => {
  const api = createLiveApi("http://x", "k", async () => new Response("<html>", { status: 200 }));
  await assert.rejects(api.me(), /not JSON/);
});

test("query omits empty values", () => assert.equal(query({ a: "", b: undefined }), ""));
