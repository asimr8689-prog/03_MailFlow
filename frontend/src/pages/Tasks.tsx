import { useState } from "react";
import { FOLLOW_UP_STATES, type FollowUpRow } from "../api/types";
import { Card, Confirm, Empty, Field, Outcome, PageHead, Query, Select, StatusBadge } from "../components/ui";
import { useSession } from "../lib/context";
import { loadEmails } from "../lib/emails";
import { toAwareIso, validateFollowUp } from "../lib/followups";
import { dateTime, label } from "../lib/format";
import { can } from "../lib/permissions";
import { href } from "../lib/router";
import { useAction, useAsync } from "../lib/useAsync";

export function Tasks() {
  const { api, me } = useSession();
  const [state, setState] = useState("");
  const [kind, setKind] = useState("");
  const [sweeping, setSweeping] = useState(false);
  const items = useAsync(() => api.listFollowUps(state || undefined), [state]);
  const action = useAction();
  const writer = can(me.role, "followup");
  const finish = (item: FollowUpRow, done: boolean) => action.run(async () => {
    await (done ? api.completeFollowUp(item.id) : api.cancelFollowUp(item.id));
    items.reload();
    return done ? "Marked complete." : "Follow-up cancelled.";
  });
  return (
    <>
      <PageHead title="Follow-up Tasks" subtitle="Detected tasks, reply reminders, deadlines and meeting responses."
        actions={writer && <button className="btn" disabled={action.busy} onClick={() => setSweeping(true)}>Run reminder sweep…</button>} />
      <div className="filters">
        <Select label="State" value={state} onChange={setState} options={FOLLOW_UP_STATES} all="All" />
        <Select label="Kind" value={kind} onChange={setKind} options={["reply_needed", "task", "deadline", "meeting"]} all="All" />
      </div>
      <Outcome error={action.error} notice={action.notice} />
      <Card>
        <Query state={items}>{(all) => {
          const rows = all.filter((f) => !kind || f.kind === kind);
          return rows.length === 0 ? <Empty title="No follow-ups match" /> : (
            <div className="scroll"><table>
              <thead><tr><th>Task</th><th>Kind</th><th>Due</th><th>State</th><th>Reminded</th><th><span className="sr">Actions</span></th></tr></thead>
              <tbody>{rows.map((f) => (
                <tr key={f.id}>
                  <td><a href={href("inbox", f.email_id)}>{f.title}</a></td><td>{label(f.kind)}</td><td>{dateTime(f.due_at)}</td><td><StatusBadge value={f.state} /></td><td>{dateTime(f.reminded_at)}</td>
                  <td>{writer && f.status === "pending" && <div className="row"><button className="btn small" disabled={action.busy} onClick={() => finish(f, true)} aria-label={`Complete ${f.title}`}>Complete</button><button className="btn small ghost" disabled={action.busy} onClick={() => finish(f, false)} aria-label={`Cancel ${f.title}`}>Cancel</button></div>}</td>
                </tr>
              ))}</tbody>
            </table></div>
          );
        }}</Query>
      </Card>
      {writer && <NewFollowUp onCreated={items.reload} />}
      {sweeping && (
        <Confirm title="Run the reminder sweep?" confirm="Run sweep" onClose={() => setSweeping(false)} onConfirm={() => action.run(async () => { const r = await api.sweep(); items.reload(); return `Sweep: ${r.reminded} reminded, ${r.escalated} escalated.`; })}>
          <p>Overdue items trigger one reminder each and long-unanswered email is escalated. Configured notification channels are used.</p>
        </Confirm>
      )}
    </>
  );
}

function NewFollowUp({ onCreated }: { onCreated: () => void }) {
  const { api } = useSession();
  const emails = useAsync(() => loadEmails(api), []);
  const [form, setForm] = useState({ email: "", title: "", due: "" });
  const action = useAction();
  return (
    <Card title="Add a follow-up">
      <Query state={emails}>{({ items }) => (
        <form noValidate onSubmit={(e: any) => {
          e.preventDefault();
          action.run(async () => {
            const problem = validateFollowUp(form.email, form.title, form.due);
            if (problem) throw new Error(problem);
            await api.createFollowUp(form.email, form.title.trim(), toAwareIso(form.due));
            setForm({ email: "", title: "", due: "" });
            onCreated();
            return "Follow-up created.";
          });
        }}>
          <div className="filters">
            <Field label="Email"><select value={form.email} onChange={(e: any) => setForm({ ...form, email: e.target.value })}><option value="">Choose…</option>{items.map(({ email }) => <option key={email.id} value={email.id}>{email.subject || "(no subject)"}</option>)}</select></Field>
            <Field label="Title"><input value={form.title} maxLength={300} onChange={(e: any) => setForm({ ...form, title: e.target.value })} /></Field>
            <Field label="Due (your local time)"><input type="datetime-local" value={form.due} onChange={(e: any) => setForm({ ...form, due: e.target.value })} /></Field>
            <button className="btn primary" disabled={action.busy}>Add follow-up</button>
          </div>
          <Outcome error={action.error} notice={action.notice} />
        </form>
      )}</Query>
    </Card>
  );
}
