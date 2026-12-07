// DEMO DATA ONLY. This client never talks to a server. It replays a snapshot produced by the
// real engine from samples/ with the mock AI (scripts/generate_demo_snapshot.py) and applies
// a simplified, in-memory imitation of the workflow. It is not a test of the backend.
import { ApiError, type MailFlowApi } from "../api/client";
import type { Analytics, AuditEvent, Draft, EmailDetail, FollowUp, FollowUpRow, Queues, RuleSet } from "../api/types";
import snapshot from "./snapshot.json";

interface Snapshot { now: string; details: EmailDetail[]; drafts: Draft[]; follow_ups: FollowUpRow[]; audit: AuditEvent[]; analytics: Analytics; queues: Queues; rules: RuleSet }

const unsupported = (what: string) => Promise.reject(new ApiError(422, "DemoUnsupported", `${what} needs a running backend; it is not available in demo mode.`));

export function createDemoApi(): MailFlowApi {
  const data = structuredClone(snapshot) as unknown as Snapshot;
  const copy = <T>(value: T): Promise<T> => Promise.resolve(structuredClone(value));
  const missing = (what: string) => new ApiError(404, "NotFoundError", `${what} not found`);
  let counter = 0;

  const draftById = (id: string): Draft => {
    const draft = data.drafts.find((d) => d.id === id);
    if (!draft) throw missing("Draft");
    return draft;
  };
  const record = (action: string, type: string, id: string) =>
    data.audit.push({ id: `demo-audit-${++counter}`, created_at: new Date(data.now).toISOString(), version: 1, actor: "demo-user", action, entity_type: type, entity_id: id, details: { demo: true } });

  async function change(id: string, version: number | null, allowed: string[], action: string, apply: (d: Draft) => void): Promise<Draft> {
    const draft = draftById(id);
    if (version !== null && draft.version !== version) throw new ApiError(409, "ConflictError", "draft changed since you reviewed it; reload and retry");
    if (!allowed.includes(draft.status)) throw new ApiError(409, "ConflictError", `not allowed while draft is '${draft.status}'`);
    apply(draft);
    draft.version += 1;
    record(action, "Draft", id);
    return structuredClone(draft);
  }

  const rows = (): FollowUpRow[] =>
    data.follow_ups.map((f) => ({ ...f, state: f.status === "pending" ? (f.due_at < data.now ? "overdue" : "pending") : (f.status as FollowUpRow["state"]) }));

  async function setFollowUp(id: string, status: "completed" | "cancelled"): Promise<FollowUp> {
    const item = data.follow_ups.find((f) => f.id === id);
    if (!item) throw missing("FollowUp");
    if (item.status !== "pending") throw new ApiError(409, "ConflictError", `follow-up is already ${item.status}`);
    item.status = status;
    item.completed_at = status === "completed" ? data.now : null;
    record(`followup.${status}`, "FollowUp", id);
    return structuredClone(item);
  }

  return {
    demo: true,
    health: () => copy({ status: "demo", version: "demo snapshot" }),
    me: () => copy({ name: "demo-user", role: "admin" as const }),
    importSamples: () => unsupported("Importing email"),
    importEml: () => unsupported("Importing email"),
    reprocess: () => unsupported("Reprocessing"),
    createDraft: () => unsupported("Drafting a reply"),
    listEmails: (filters, limit, offset) => {
      const items = data.details
        .filter(({ email, analysis }) =>
          (!filters.category || analysis?.category === filters.category) &&
          (!filters.priority || analysis?.priority === filters.priority) &&
          (!filters.queue || email.queue === filters.queue) &&
          (!filters.status || email.status === filters.status) &&
          (filters.needs_human === undefined || email.needs_human === filters.needs_human))
        .map(({ email, analysis }) => ({ email, analysis }));
      return copy({ total: items.length, items: items.slice(offset, offset + limit) });
    },
    emailDetail: async (id) => {
      const detail = data.details.find((d) => d.email.id === id);
      if (!detail) throw missing("Email");
      return structuredClone({ ...detail, drafts: data.drafts.filter((d) => d.email_id === id), follow_ups: data.follow_ups.filter((f) => f.email_id === id) });
    },
    listDrafts: (status) => copy(data.drafts.filter((d) => !status || d.status === status)),
    getDraft: async (id) => structuredClone(draftById(id)),
    // The backend re-runs its safety review after an edit; the demo cannot, so warnings are kept.
    editDraft: (id, version, patch) => change(id, version, ["pending_approval", "approved", "rejected"], "draft.edited", (d) => {
      Object.assign(d, patch, { edited: true, status: "pending_approval", approved_by: "", approved_hash: "", decision_note: "", decided_at: null });
    }),
    approveDraft: async (id, version, acknowledge) => {
      const draft = draftById(id);
      if (draft.warnings.includes("unfilled_placeholder")) throw new ApiError(409, "ConflictError", "fill in all placeholders before approval");
      if (draft.warnings.length && !acknowledge) throw new ApiError(409, "ConflictError", "draft has warnings that must be acknowledged");
      return change(id, version, ["pending_approval"], "draft.approved", (d) => Object.assign(d, { status: "approved", approved_by: "demo-user", decided_at: data.now }));
    },
    rejectDraft: (id, version, reason) => change(id, version, ["pending_approval", "approved"], "draft.rejected", (d) => Object.assign(d, { status: "rejected", approved_by: "", decision_note: reason, decided_at: data.now })),
    cancelDraft: (id, version, reason) => change(id, version, ["pending_approval", "approved", "rejected"], "draft.cancelled", (d) => Object.assign(d, { status: "cancelled", approved_by: "", decision_note: reason, decided_at: data.now })),
    sendDraft: async (id) => {
      const draft = await change(id, null, ["approved"], "send.succeeded", (d) => { d.status = "sent"; });
      return { id: `demo-send-${++counter}`, created_at: data.now, version: 1, draft_id: id, email_id: draft.email_id, fingerprint: "demo", status: "sent", transport: "demo (nothing sent)", external_id: "", error: "", sent_at: data.now };
    },
    resolveSend: (id, delivered) => change(id, null, ["send_uncertain", "sending"], "send.resolved", (d) => { d.status = delivered ? "sent" : "pending_approval"; }),
    listFollowUps: (state) => copy(rows().filter((f) => !state || f.state === state)),
    createFollowUp: async (emailId, title, dueAt) => {
      if (!data.details.some((d) => d.email.id === emailId)) throw missing("Email");
      const item: FollowUpRow = { id: `demo-fu-${++counter}`, created_at: data.now, version: 1, email_id: emailId, dedupe_key: `demo-${counter}`, kind: "task", title, due_at: dueAt, status: "pending", reminded_at: null, completed_at: null, state: "pending" };
      data.follow_ups.push(item);
      record("followup.created", "FollowUp", item.id);
      return structuredClone(item);
    },
    sweep: async () => {
      const due = data.follow_ups.filter((f) => f.status === "pending" && f.due_at < data.now && !f.reminded_at);
      due.forEach((f) => { f.reminded_at = data.now; record("followup.reminded", "FollowUp", f.id); });
      return { reminded: due.length, escalated: 0 };
    },
    completeFollowUp: (id) => setFollowUp(id, "completed"),
    cancelFollowUp: (id) => setFollowUp(id, "cancelled"),
    queues: () => copy(data.queues),
    rules: () => copy(data.rules),
    audit: (entity) => copy(data.audit.filter((e) => !entity || e.entity_id === entity)),
    analytics: () => {
      const result = structuredClone(data.analytics);
      for (const status of Object.keys(result.drafts.by_status)) result.drafts.by_status[status] = data.drafts.filter((d) => d.status === status).length;
      const states = rows().map((f) => f.state);
      result.follow_ups = { pending: states.filter((s) => s === "pending").length, overdue: states.filter((s) => s === "overdue").length, completed: states.filter((s) => s === "completed").length };
      const approved = data.audit.filter((e) => e.action === "draft.approved").length;
      const rejected = data.audit.filter((e) => e.action === "draft.rejected").length;
      Object.assign(result.drafts, { approval_decisions: approved, rejection_decisions: rejected, approval_rate: approved + rejected ? approved / (approved + rejected) : null, sent: data.drafts.filter((d) => d.status === "sent").length });
      return copy(result);
    },
  };
}
