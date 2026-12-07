import { useState } from "react";
import { ApiError } from "../api/client";
import type { Draft } from "../api/types";
import { useSession } from "../lib/context";
import { approvalBlocker, draftActions, validateDraft } from "../lib/drafts";
import { dateTime, label, warningText } from "../lib/format";
import { href } from "../lib/router";
import { useAction } from "../lib/useAsync";
import { Alert, Badge, Card, Confirm, Field, Outcome, StatusBadge } from "./ui";

/** Review, revise and decide on one draft. Approve and Send are always separate steps. */
export function DraftReview({ draft, onChanged }: { draft: Draft; onChanged: () => void }) {
  const { api, me } = useSession();
  // Editor state belongs to one draft version; a newer version replaces it (the parent keys on id).
  const [edit, setEdit] = useState({ version: draft.version, subject: draft.subject, body: draft.body });
  const [ack, setAck] = useState(false);
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState<"" | "send" | "reject" | "cancel" | "delivered" | "undelivered">("");
  const { busy, error, notice, run } = useAction();
  if (edit.version !== draft.version) {
    setEdit({ version: draft.version, subject: draft.subject, body: draft.body });
    setAck(false);
  }
  const dirty = edit.subject !== draft.subject || edit.body !== draft.body;
  const allowed = draftActions(draft, me.role);
  const invalid = validateDraft(edit.subject, edit.body);
  const blocker = approvalBlocker(draft, dirty, ack);

  const act = (task: () => Promise<string>) => run(async () => {
    try {
      const message = await task();
      onChanged();
      return message;
    } catch (e) {
      // Refresh after conflicts and failed sends so the screen shows the stored state. Never retry.
      if (e instanceof ApiError && (e.status === 409 || e.status === 502 || e.status === 0)) onChanged();
      throw e;
    }
  });

  const decide = (kind: string) => {
    if (kind === "send") return act(async () => { const r = await api.sendDraft(draft.id); return `Send recorded as “${r.status}” via transport “${r.transport}”.`; });
    if (kind === "reject") return act(async () => { await api.rejectDraft(draft.id, draft.version, reason); return "Draft rejected."; });
    if (kind === "cancel") return act(async () => { await api.cancelDraft(draft.id, draft.version, reason); return "Draft cancelled."; });
    return act(async () => { await api.resolveSend(draft.id, kind === "delivered"); return "Send resolved."; });
  };

  return (
    <Card title={`Draft to ${draft.to_address}`} actions={<><StatusBadge value={draft.status} />{draft.is_mock && <Badge tone="info">Mock AI</Badge>}{draft.edited && <Badge>Edited</Badge>}</>}>
      <p className="muted">{label(draft.tone)} tone · version {draft.version} · created {dateTime(draft.created_at)} · <a href={href("inbox", draft.email_id)}>Open source email</a></p>
      {draft.approved_by && <p>Approved by <strong>{draft.approved_by}</strong> on {dateTime(draft.decided_at)}.</p>}
      {draft.decision_note && <p>Decision note: {draft.decision_note}</p>}
      {draft.status === "send_uncertain" && <Alert>Delivery state is unknown. It is never retried automatically. An admin must check the mail system, then resolve it.</Alert>}
      <Field label="Subject"><input value={edit.subject} maxLength={500} readOnly={!allowed.edit} onChange={(e: any) => setEdit({ ...edit, subject: e.target.value })} /></Field>
      <Field label="Body"><textarea rows={12} value={edit.body} readOnly={!allowed.edit} onChange={(e: any) => setEdit({ ...edit, body: e.target.value })} /></Field>
      {draft.warnings.length > 0 && (
        <Alert tone="warn">
          <strong>Safety warnings (heuristic, not a fact check)</strong>
          <ul>{draft.warnings.map((w) => <li key={w}>{warningText(w)}</li>)}</ul>
          {allowed.approve && !draft.warnings.includes("unfilled_placeholder") && (
            <label className="check"><input type="checkbox" checked={ack} onChange={(e: any) => setAck(e.target.checked)} />I have checked these warnings</label>
          )}
        </Alert>
      )}
      {dirty && <Alert tone="info">Unsaved changes. Saving voids any earlier approval.{invalid ? ` ${invalid}` : ""}</Alert>}
      <Outcome error={error} notice={notice} />
      <div className="row wrap">
        {allowed.edit && <>
          <button className="btn" disabled={busy || !dirty || Boolean(invalid)} onClick={() => act(async () => { await api.editDraft(draft.id, draft.version, { subject: edit.subject, body: edit.body }); return "Revision saved. It needs approval."; })}>Save revision</button>
          <button className="btn ghost" disabled={busy || !dirty} onClick={() => setEdit({ version: draft.version, subject: draft.subject, body: draft.body })}>Discard</button>
        </>}
        <span className="spacer" />
        {allowed.cancel && <button className="btn" disabled={busy} onClick={() => setAsking("cancel")}>Cancel draft</button>}
        {allowed.reject && <button className="btn" disabled={busy} onClick={() => setAsking("reject")}>Reject</button>}
        {allowed.approve && <button className="btn primary" disabled={busy || Boolean(blocker)} title={blocker ?? ""} onClick={() => act(async () => { await api.approveDraft(draft.id, draft.version, ack); return "Approved. Nothing has been sent yet."; })}>Approve</button>}
        {allowed.send && <button className="btn primary" disabled={busy || dirty} onClick={() => setAsking("send")}>Send…</button>}
        {allowed.resolve && <>
          <button className="btn" disabled={busy} onClick={() => setAsking("delivered")}>Mark as delivered</button>
          <button className="btn" disabled={busy} onClick={() => setAsking("undelivered")}>Mark as not delivered</button>
        </>}
      </div>
      {allowed.approve && blocker && <p className="muted">{blocker}</p>}
      {asking === "send" && (
        <Confirm title="Send this reply?" confirm="Send now" danger onClose={() => setAsking("")} onConfirm={() => decide("send")}>
          <p>To <strong>{draft.to_address}</strong>: “{draft.subject}”.</p>
          <p>{api.demo ? "Demo mode: nothing is sent." : "The server's configured sender decides what happens. The default is a dry run, but the API does not report which sender is active; with SMTP enabled this delivers real email."}</p>
        </Confirm>
      )}
      {(asking === "reject" || asking === "cancel") && (
        <Confirm title={asking === "reject" ? "Reject this draft?" : "Cancel this draft?"} confirm={asking === "reject" ? "Reject draft" : "Cancel draft"} danger onClose={() => setAsking("")} onConfirm={() => decide(asking)}>
          <Field label="Reason (optional)"><input value={reason} maxLength={1000} onChange={(e: any) => setReason(e.target.value)} /></Field>
        </Confirm>
      )}
      {(asking === "delivered" || asking === "undelivered") && (
        <Confirm title="Resolve uncertain send" confirm="I have verified this" danger onClose={() => setAsking("")} onConfirm={() => decide(asking)}>
          <p>{asking === "delivered" ? "Record the reply as delivered." : "Record it as not delivered. The draft returns to review and needs a new approval."}</p>
        </Confirm>
      )}
    </Card>
  );
}
