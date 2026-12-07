// Contract checks that read the Python source, so drift between the two halves fails a test.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createLiveApi } from "../src/api/client";
import * as types from "../src/api/types";
import { ROLE_PERMISSIONS } from "../src/lib/permissions";
import { CHANNELS } from "../src/lib/rules";

const py = (path: string) => readFileSync(new URL(`../../mailflow/${path}`, import.meta.url), "utf8");
const models = py("core/models.py");
const enumValues = (name: string) => {
  const block = models.split(`class ${name}(StrEnum):`)[1]!.split("\n\n\n")[0]!;
  return [...block.matchAll(/= "([^"]+)"/g)].map((m) => m[1]!);
};
const fields = (name: string) => {
  const block = models.split(`class ${name}(Record):`)[1]!.split("\n\n\n")[0]!;
  return [...block.matchAll(/^ {4}(\w+):/gm)].map((m) => m[1]!);
};

test("enums match core/models.py", () => {
  assert.deepEqual([...types.CATEGORIES], enumValues("Category"));
  assert.deepEqual([...types.PRIORITIES], enumValues("Priority"));
  assert.deepEqual([...types.TONES], enumValues("Tone"));
  assert.deepEqual([...types.EMAIL_STATUSES], enumValues("EmailStatus"));
  assert.deepEqual([...types.DRAFT_STATUSES], enumValues("DraftStatus"));
});

test("record interfaces declare exactly the Python fields", () => {
  const source = readFileSync(new URL("../src/api/types.ts", import.meta.url), "utf8");
  for (const name of ["Email", "Analysis", "Draft", "SendRecord", "FollowUp", "AuditEvent"]) {
    const block = source.split(`export interface ${name} extends Base {`)[1]!.split(/\n\}/)[0]!;
    // Strip nested object types before collecting top-level property names.
    const flat = block.replace(/\{[^{}]*\}/g, "x");
    const declared = [...flat.matchAll(/(?:^|;)\s*(\w+):/gm)].map((m) => m[1]!);
    assert.deepEqual(declared.sort(), fields(name).sort(), name);
  }
});

test("roles match core/security.py", () => {
  const block = py("core/security.py").split("ROLE_PERMISSIONS = {")[1]!.split("\n}")[0]!;
  const parsed = Object.fromEntries([...block.matchAll(/"(\w+)": \{([^}]*)\}/g)].map((m) => [m[1], [...m[2]!.matchAll(/"(\w+)"/g)].map((x) => x[1]).sort()]));
  assert.deepEqual(Object.fromEntries(Object.entries(ROLE_PERMISSIONS).map(([k, v]) => [k, [...v].sort()])), parsed);
});

test("notification channels match core/config.py", () => {
  const match = py("core/config.py").match(/channels = \(([^)]*)\)/)!;
  assert.deepEqual([...CHANNELS], [...match[1]!.matchAll(/"(\w+)"/g)].map((m) => m[1]));
});

test("every client call targets a declared route, and every route is used", async () => {
  const declared = [...py("api/routes.py").matchAll(/@router\.(get|post|patch)\(\s*"([^"]+)"/g)].map((m) => `${m[1]!.toUpperCase()} /api/v1${m[2]!.replace(/\{\w+\}/g, "{}")}`);
  const seen: string[] = [];
  const api = createLiveApi("http://x", "k", async (url, init) => {
    const path = new URL(url).pathname.replace(/ID/g, "{}");
    seen.push(`${init.method} ${path}`);
    return new Response("{}", { status: 200 });
  });
  const ID = "ID";
  await Promise.all([api.health(), api.me(), api.importSamples(), api.importEml(new Blob(["x"])), api.listEmails({}, 1, 0), api.emailDetail(ID), api.reprocess(ID), api.createDraft(ID, "formal"), api.listDrafts(), api.getDraft(ID), api.editDraft(ID, 1, {}), api.approveDraft(ID, 1, false), api.rejectDraft(ID, 1, ""), api.cancelDraft(ID, 1, ""), api.sendDraft(ID), api.resolveSend(ID, true), api.listFollowUps(), api.createFollowUp(ID, "t", "d"), api.sweep(), api.completeFollowUp(ID), api.cancelFollowUp(ID), api.queues(), api.rules(), api.audit(), api.analytics()]);
  const used = new Set(seen);
  for (const call of used) assert.ok(call === "GET /health" || declared.includes(call), `undeclared: ${call}`);
  // ingest (JSON) is the one route without a screen: the UI imports .eml files and samples instead.
  assert.deepEqual(declared.filter((r) => !used.has(r)), ["POST /api/v1/emails/ingest"]);
});
