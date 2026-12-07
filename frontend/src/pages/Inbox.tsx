import { useState } from "react";
import { CATEGORIES, EMAIL_STATUSES, PRIORITIES, TONES, type EmailRow, type Tone } from "../api/types";
import { Alert, Badge, Card, Empty, EmailBadges, Field, Outcome, PageHead, Query, Select, StatusBadge } from "../components/ui";
import { useSession } from "../lib/context";
import { loadEmails, searchEmails } from "../lib/emails";
import { bytes, dateTime, label } from "../lib/format";
import { can } from "../lib/permissions";
import { href } from "../lib/router";
import { useAction, useAsync } from "../lib/useAsync";

export function EmailList({ rows, selected, page }: { rows: EmailRow[]; selected: string; page: string }) {
  return (
    <ul className="list mail">
      {rows.map(({ email, analysis }) => (
        <li key={email.id}>
          <a href={href(page, email.id)} aria-current={selected === email.id ? "true" : undefined}>
            <span className="muted">{email.sender_name || email.sender} · {dateTime(email.received_at)}</span>
            <strong>{email.subject || "(no subject)"}</strong>
            <EmailBadges email={email} analysis={analysis} />
          </a>
        </li>
      ))}
    </ul>
  );
}

export function Inbox({ id }: { id: string }) {
  const { api, me } = useSession();
  const [filters, setFilters] = useState({ category: "", priority: "", status: "", queue: "", human: "" });
  const [text, setText] = useState("");
  const set = (key: string) => (value: string) => setFilters({ ...filters, [key]: value });
  const emails = useAsync(() => loadEmails(api, {
    category: filters.category, priority: filters.priority, status: filters.status, queue: filters.queue,
    needs_human: filters.human === "" ? undefined : filters.human === "yes",
  }), [filters]);
  const queues = useAsync(() => api.queues(), []);
  const upload = useAction();
  const queueNames = [...new Set([...Object.keys(queues.data ?? {}), ...(filters.queue ? [filters.queue] : [])])];

  return (
    <>
      <PageHead title="Inbox" subtitle="Ingested email with category, priority and routing." actions={<>
        {can(me.role, "ingest") && !api.demo && (
          <label className="btn file">Import .eml
            <input type="file" accept=".eml,message/rfc822" disabled={upload.busy} onChange={(e: any) => {
              const file: File | undefined = e.target.files?.[0];
              e.target.value = "";
              if (file) upload.run(async () => {
                if (file.size > 1_000_000) throw new Error("Choose a .eml file under 1 MB.");
                const result = await api.importEml(file);
                emails.reload();
                return result.duplicate ? "Already imported; duplicate ignored." : "Email imported.";
              });
            }} />
          </label>
        )}
        {can(me.role, "admin") && !api.demo && (
          <button className="btn" disabled={upload.busy} onClick={() => upload.run(async () => {
            const r = await api.importSamples();
            emails.reload(); queues.reload();
            return `Samples: ${r.ingested} imported, ${r.duplicates} duplicates, ${r.errors.length} errors.`;
          })}>Import synthetic samples</button>
        )}
        <button className="btn" onClick={emails.reload}>Refresh</button>
      </>} />
      <Outcome error={upload.error} notice={upload.notice} />
      <div className="filters">
        <Field label="Search"><input type="search" placeholder="Subject, sender, text…" value={text} onChange={(e: any) => setText(e.target.value)} /></Field>
        <Select label="Category" value={filters.category} onChange={set("category")} options={CATEGORIES} all="All" />
        <Select label="Priority" value={filters.priority} onChange={set("priority")} options={PRIORITIES} all="All" />
        <Select label="Status" value={filters.status} onChange={set("status")} options={EMAIL_STATUSES} all="All" />
        <Field label="Queue"><select value={filters.queue} onChange={(e: any) => set("queue")(e.target.value)}><option value="">All</option>{queueNames.map((q) => <option key={q}>{q}</option>)}</select></Field>
        <Field label="Needs human"><select value={filters.human} onChange={(e: any) => set("human")(e.target.value)}><option value="">All</option><option value="yes">Yes</option><option value="no">No</option></select></Field>
      </div>
      <div className="split">
        <Card>
          <Query state={emails}>{({ total, items }) => {
            const rows = searchEmails(items, text);
            return (
              <>
                <p className="muted" role="status">{rows.length} shown of {total}. Search runs in the browser over {items.length} loaded.</p>
                {rows.length === 0 ? <Empty title="No matching email">{total === 0 ? "Import email or clear the filters." : "Try another search."}</Empty> : <EmailList rows={rows} selected={id} page="inbox" />}
              </>
            );
          }}</Query>
        </Card>
        {id ? <EmailDetailView key={id} id={id} onChanged={emails.reload} /> : <Card><Empty title="Select an email">Its content, analysis, drafts and follow-ups appear here.</Empty></Card>}
      </div>
    </>
  );
}

function EmailDetailView({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { api, me, prefs } = useSession();
  const detail = useAsync(() => api.emailDetail(id), [id]);
  const [tone, setTone] = useState(prefs.defaultTone);
  const action = useAction();
  const refresh = () => { detail.reload(); onChanged(); };
  return (
    <div className="stack">
      <Query state={detail}>{({ email, analysis, drafts, follow_ups, history }) => (
        <>
          <Card title={email.subject || "(no subject)"} actions={<StatusBadge value={email.status} />}>
            <p className="muted">From {email.sender_name} &lt;{email.sender}&gt; to {email.recipients.join(", ")}<br />Sent {dateTime(email.sent_at)} · source {email.source} · queue {email.queue || "—"}</p>
            <EmailBadges email={email} analysis={analysis} />
            {email.human_reasons.length > 0 && <p>Needs attention because: {email.human_reasons.map(label).join(", ")}.</p>}
            {email.flags.length > 0 && <Alert tone="warn">Safety flags: {email.flags.map(label).join(", ")}</Alert>}
            {/* Rendered as text only: email content is untrusted. */}
            <pre className="mail-body">{email.body || "(empty body)"}</pre>
            {email.attachments.length > 0 && (
              <ul>{email.attachments.map((a, i) => <li key={i}>{a.filename} ({bytes(a.size)}) {a.allowed ? <Badge>Metadata only</Badge> : <Badge tone="bad">Blocked: {a.reason}</Badge>}</li>)}</ul>
            )}
            <Outcome error={action.error} notice={action.notice} />
            <div className="row wrap">
              {analysis && <a className="btn" href={href("analysis", email.id)}>View AI analysis</a>}
              {["failed", "received"].includes(email.status) && can(me.role, "ingest") && <button className="btn" disabled={action.busy} onClick={() => action.run(async () => { await api.reprocess(id); refresh(); return "Reprocessed."; })}>Reprocess</button>}
              {can(me.role, "draft") && analysis && analysis.category !== "spam" && !api.demo && (
                <>
                  <Select label="Tone" value={tone} onChange={setTone} options={TONES} />
                  <button className="btn primary" disabled={action.busy} onClick={() => action.run(async () => { await api.createDraft(id, tone as Tone); refresh(); return "Draft created. It waits for approval."; })}>Generate reply draft</button>
                </>
              )}
            </div>
          </Card>
          {analysis && <Card title="Summary"><p>{analysis.summary}</p></Card>}
          <Card title="Reply drafts">
            {drafts.length === 0 ? <Empty title="No drafts" /> : <ul className="list">{drafts.map((d) => <li key={d.id}><a href={href("drafts", d.id)}><strong>{d.subject}</strong><StatusBadge value={d.status} /></a></li>)}</ul>}
          </Card>
          <Card title="Follow-ups">
            {follow_ups.length === 0 ? <Empty title="No follow-ups" /> : <ul className="list">{follow_ups.map((f) => <li key={f.id}><div><strong>{f.title}</strong><span className="muted">{label(f.kind)} · due {dateTime(f.due_at)}</span><StatusBadge value={f.status} /></div></li>)}</ul>}
          </Card>
          {history.length > 0 && <Card title="Earlier messages from this sender in the thread"><ul className="list">{history.map((h) => <li key={h.id}><a href={href("inbox", h.id)}><strong>{h.subject}</strong><span className="muted">{dateTime(h.sent_at)}</span></a></li>)}</ul></Card>}
        </>
      )}</Query>
    </div>
  );
}
