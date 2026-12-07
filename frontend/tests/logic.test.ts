import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Draft, EmailRow } from "../src/api/types";
import { createDemoApi } from "../src/demo/demoApi";
import { validateConnection } from "../src/lib/connection";
import { approvalBlocker, draftActions, validateDraft } from "../src/lib/drafts";
import { loadEmails, searchEmails } from "../src/lib/emails";
import { toAwareIso, validateFollowUp } from "../src/lib/followups";
import { cost, percent, warningText } from "../src/lib/format";
import { href, parseHash } from "../src/lib/router";
import { emptyForm, exportRules, fromForm, toForm, toWorkspace, validateForm } from "../src/lib/rules";

const draft = (over: Partial<Draft> = {}) => ({ status: "pending_approval", warnings: [], ...over }) as unknown as Draft;

test("controls follow role and status", () => {
  assert.equal(draftActions(draft(), "viewer").edit, false);
  assert.equal(draftActions(draft(), "agent").approve, false);
  assert.equal(draftActions(draft(), "reviewer").approve, true);
  assert.equal(draftActions(draft(), "reviewer").send, false);
  assert.equal(draftActions(draft({ status: "approved" }), "reviewer").send, true);
  assert.equal(draftActions(draft({ status: "send_uncertain" }), "reviewer").resolve, false);
  assert.equal(draftActions(draft({ status: "send_uncertain" }), "admin").resolve, true);
  assert.equal(draftActions(draft({ status: "sent" }), "admin").edit, false);
});

test("approval is blocked by edits, placeholders and unacknowledged warnings", () => {
  assert.match(approvalBlocker(draft(), true, false)!, /Save or discard/);
  assert.match(approvalBlocker(draft({ warnings: ["unfilled_placeholder"] }), false, true)!, /placeholders/);
  assert.match(approvalBlocker(draft({ warnings: ["commitment:guarantee"] }), false, false)!, /Acknowledge/);
  assert.equal(approvalBlocker(draft({ warnings: ["commitment:guarantee"] }), false, true), null);
});

test("form validation", () => {
  assert.ok(validateDraft("a\nBcc: x", "body"));
  assert.ok(validateDraft("s", "  "));
  assert.equal(validateDraft("s", "body"), null);
  assert.ok(validateFollowUp("", "t", "2026-12-04T10:00"));
  assert.ok(validateFollowUp("e", "t", ""));
  assert.equal(validateFollowUp("e", "t", "2026-12-04T10:00"), null);
  assert.match(toAwareIso("2026-12-04T10:00"), /Z$/);
  assert.ok(validateConnection("http://example.com", "k"));
  assert.ok(validateConnection("ftp://localhost", "k"));
  assert.ok(validateConnection("http://localhost:8000", ""));
  assert.equal(validateConnection("http://localhost:8000", "abc"), null);
});

const shipped = JSON.parse(readFileSync(new URL("../../config/rules.json", import.meta.url), "utf8"));

test("shipped rules survive the editor unchanged in meaning", () => {
  for (const rule of shipped.rules) {
    assert.deepEqual(fromForm(toForm(rule)), rule, rule.name);
    assert.deepEqual(validateForm(toForm(rule), []), [], rule.name);
  }
  assert.deepEqual(exportRules(toWorkspace(shipped)), shipped);
});

test("disabled rules are not exported; bad rules are refused", () => {
  const workspace = toWorkspace(shipped);
  workspace.rules[0]!.enabled = false;
  const out = exportRules(workspace);
  assert.equal(out.rules.length, shipped.rules.length - 1);
  assert.ok(!("enabled" in out.rules[0]!));
  const bad = { ...emptyForm(), name: "x", max_confidence: "2", follow_up_hours: "-1", category: ["nope"] };
  assert.equal(validateForm(bad, ["x"]).length, 4);
  assert.deepEqual(validateForm({ ...emptyForm(), name: "n", require_human: false }, []), ["Add at least one action."]);
});

test("email paging stops at the total and search matches all terms", async () => {
  const demo = createDemoApi();
  const { total, items } = await loadEmails({ ...demo, listEmails: (f, _l, offset) => demo.listEmails(f, 2, offset) });
  assert.equal(items.length, total);
  assert.equal(new Set(items.map((r) => r.email.id)).size, total);
  assert.equal(searchEmails(items as EmailRow[], "URGENT charge").length, 1);
  assert.equal(searchEmails(items, "zzzz").length, 0);
});

test("demo mode is labelled, enforces approval and refuses AI work", async () => {
  const demo = createDemoApi();
  assert.equal(demo.demo, true);
  const [first] = await demo.listDrafts("pending_approval");
  await assert.rejects(demo.sendDraft(first!.id), /not allowed/);
  await assert.rejects(demo.approveDraft(first!.id, 99, false), /reload/);
  const approved = await demo.approveDraft(first!.id, first!.version, false);
  const edited = await demo.editDraft(first!.id, approved.version, { body: "new" });
  assert.equal(edited.status, "pending_approval");
  assert.equal(edited.approved_by, "");
  await demo.approveDraft(first!.id, edited.version, false);
  assert.match((await demo.sendDraft(first!.id)).transport, /nothing sent/);
  await assert.rejects(demo.createDraft("x", "formal"), /demo mode/);
  assert.equal((await demo.analytics()).drafts.sent, 1);
  assert.equal((await createDemoApi().analytics()).drafts.sent, 0, "each session starts fresh");
});

test("unknown values are not shown as zero", () => {
  assert.equal(cost(null), "not available");
  assert.equal(percent(null), "n/a");
  assert.match(warningText("unsupported_detail:$500"), /\$500/);
});

test("hash routes round-trip", () => assert.deepEqual(parseHash(href("inbox", "a b")), { page: "inbox", id: "a b" }));
