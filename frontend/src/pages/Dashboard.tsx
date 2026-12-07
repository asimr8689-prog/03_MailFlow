import { BarList, Columns, Stat } from "../components/charts";
import { Alert, Card, Empty, EmailBadges, PageHead, Query } from "../components/ui";
import { useSession } from "../lib/context";
import { dateTime, label } from "../lib/format";
import { can } from "../lib/permissions";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";

export function Dashboard() {
  const { api, me } = useSession();
  const auditor = can(me.role, "audit");
  const stats = useAsync(async () => {
    const [analytics, pending, queues] = await Promise.all([api.analytics(), api.listDrafts("pending_approval"), api.queues()]);
    return { analytics, pending, queues };
  }, []);
  const activity = useAsync(async () => ({
    events: auditor ? (await api.audit()).slice(-12).reverse() : [],
    recent: (await api.listEmails({}, 6, 0)).items,
  }), []);
  return (
    <>
      <PageHead title="Dashboard" subtitle="Email volume, routing and work waiting for people." actions={<button className="btn" onClick={() => { stats.reload(); activity.reload(); }}>Refresh</button>} />
      <Query state={stats}>{({ analytics, pending, queues }) => (
        <>
          <div className="grid stats">
            <Stat name="Emails" value={analytics.email_volume.total} to={href("inbox")} />
            <Stat name="Need a human" value={analytics.email_volume.needs_human} />
            <Stat name="Escalated" value={analytics.email_volume.escalated} />
            <Stat name="Pending approvals" value={pending.length} to={href("approvals")} />
            <Stat name="Overdue follow-ups" value={analytics.follow_ups.overdue} to={href("tasks")} />
            <Stat name="Replies sent" value={analytics.drafts.sent} hint="by the configured sender" />
          </div>
          {analytics.email_volume.total === 0 && <Alert tone="info">No email yet. Import the synthetic samples from the <a href={href("inbox")}>Inbox</a> (admin).</Alert>}
          <div className="grid two">
            <Card title="Categorised messages"><BarList title="Emails by category" data={analytics.categories} /></Card>
            <Card title="Priority breakdown"><BarList title="Emails by priority" data={analytics.priorities} /></Card>
            <Card title="Email volume by day received"><Columns title="Emails per day" data={analytics.email_volume.by_day} /></Card>
            <Card title="Open queues">
              {Object.keys(queues).length === 0 ? <Empty title="No open queues" /> : (
                <div className="scroll"><table><thead><tr><th>Queue</th><th>Open</th><th>Needs human</th><th>Escalated</th></tr></thead>
                  <tbody>{Object.entries(queues).map(([name, q]) => <tr key={name}><td>{name}</td><td>{q.open}</td><td>{q.needs_human}</td><td>{q.escalated}</td></tr>)}</tbody></table></div>
              )}
            </Card>
          </div>
          <Card title="Pending approvals" actions={<a className="btn small" href={href("approvals")}>Open approval center</a>}>
            {pending.length === 0 ? <Empty title="Nothing waiting for approval" /> : (
              <ul className="list">{pending.slice(0, 5).map((d) => <li key={d.id}><a href={href("approvals", d.id)}><strong>{d.subject}</strong><span className="muted">{d.to_address} · {d.warnings.length} warning(s)</span></a></li>)}</ul>
            )}
          </Card>
        </>
      )}</Query>
      <Query state={activity}>{({ events, recent }) => (
        <div className="grid two">
          <Card title="Automation activity">
            {!auditor ? <Empty title="Audit log requires the admin role" /> : events.length === 0 ? <Empty title="No activity yet" /> : (
              <ul className="list">{events.map((e) => <li key={e.id}><div><strong>{label(e.action)}</strong><span className="muted">{e.actor} · {dateTime(e.created_at)}</span></div></li>)}</ul>
            )}
          </Card>
          <Card title="Recent email">
            {recent.length === 0 ? <Empty title="No email yet" /> : (
              <ul className="list">{recent.map(({ email, analysis }) => <li key={email.id}><a href={href("inbox", email.id)}><strong>{email.subject || "(no subject)"}</strong><span className="muted">{email.sender} · {dateTime(email.received_at)}</span><EmailBadges email={email} analysis={analysis} /></a></li>)}</ul>
            )}
          </Card>
        </div>
      )}</Query>
    </>
  );
}
