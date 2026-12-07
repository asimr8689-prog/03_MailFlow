import { useState } from "react";
import { DRAFT_STATUSES, type Draft } from "../api/types";
import { DraftReview } from "../components/DraftReview";
import { Card, Empty, PageHead, Query, Select, StatusBadge } from "../components/ui";
import { useSession } from "../lib/context";
import { dateTime } from "../lib/format";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";

/** Shared by Reply Drafts (all drafts) and the Approval Center (those needing a decision). */
function DraftWorkspace({ page, id, drafts, reload, empty }: { page: string; id: string; drafts: Draft[]; reload: () => void; empty: string }) {
  const { api } = useSession();
  // The selected draft stays visible even after a decision moves it out of the list.
  const selected = useAsync(async () => (id ? api.getDraft(id) : null), [id]);
  const changed = () => { selected.reload(); reload(); };
  return (
    <div className="split">
      <Card>
        {drafts.length === 0 ? <Empty title={empty} /> : (
          <ul className="list mail">{[...drafts].reverse().map((d) => (
            <li key={d.id}><a href={href(page, d.id)} aria-current={id === d.id ? "true" : undefined}>
              <span className="muted">{d.to_address} · {dateTime(d.created_at)}</span><strong>{d.subject}</strong>
              <span className="badges"><StatusBadge value={d.status} />{d.warnings.length > 0 && <span className="badge badge-warn">{d.warnings.length} warning(s)</span>}</span>
            </a></li>
          ))}</ul>
        )}
      </Card>
      <div className="stack">
        {!id ? <Card><Empty title="Select a draft">Nothing is ever sent automatically.</Empty></Card>
          : <Query state={selected}>{(draft) => draft && <DraftReview key={draft.id} draft={draft} onChanged={changed} />}</Query>}
      </div>
    </div>
  );
}

export function Drafts({ id }: { id: string }) {
  const { api } = useSession();
  const [status, setStatus] = useState("");
  const drafts = useAsync(() => api.listDrafts(status || undefined), [status]);
  return (
    <>
      <PageHead title="Reply Drafts" subtitle="Review and revise AI-generated replies. Generate new ones from an email in the Inbox." />
      <div className="filters"><Select label="Status" value={status} onChange={setStatus} options={DRAFT_STATUSES} all="All" /></div>
      <Query state={drafts}>{(rows) => <DraftWorkspace page="drafts" id={id} drafts={rows} reload={drafts.reload} empty="No drafts" />}</Query>
    </>
  );
}

const QUEUES = [
  ["pending_approval", "Awaiting approval"],
  ["approved", "Approved, not sent"],
  ["send_uncertain", "Delivery uncertain"],
  ["sending", "Send interrupted"],
] as const;

export function Approvals({ id }: { id: string }) {
  const { api, me } = useSession();
  const [status, setStatus] = useState<string>("pending_approval");
  const drafts = useAsync(() => api.listDrafts(), []);
  return (
    <>
      <PageHead title="Approval Center" subtitle="Approve, reject or revise proposed replies before anything is executed." actions={<button className="btn" onClick={drafts.reload}>Refresh</button>} />
      {!["reviewer", "admin"].includes(me.role) && <p className="muted">Your role ({me.role}) cannot approve or send.</p>}
      <Query state={drafts}>{(all) => (
        <>
          <div className="tabs" role="group" aria-label="Approval queues">
            {QUEUES.map(([key, text]) => <button key={key} className="tab" aria-pressed={status === key} onClick={() => setStatus(key)}>{text} <span className="count">{all.filter((d) => d.status === key).length}</span></button>)}
          </div>
          <DraftWorkspace page="approvals" id={id} drafts={all.filter((d) => d.status === status)} reload={drafts.reload} empty="This queue is empty" />
        </>
      )}</Query>
    </>
  );
}
