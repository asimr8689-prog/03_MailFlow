import { Alert, Badge, Card, Empty, PageHead, PriorityBadge, Query } from "../components/ui";
import { useSession } from "../lib/context";
import { loadEmails } from "../lib/emails";
import { dateTime, label } from "../lib/format";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";
import { EmailList } from "./Inbox";

export function AnalysisPage({ id }: { id: string }) {
  const { api } = useSession();
  const emails = useAsync(() => loadEmails(api), []);
  return (
    <>
      <PageHead title="AI Analysis" subtitle="What the configured provider extracted from each email. Review before relying on it." />
      <div className="split">
        <Card><Query state={emails}>{({ items }) => items.length === 0 ? <Empty title="No email to analyse" /> : <EmailList rows={items} selected={id} page="analysis" />}</Query></Card>
        {id ? <Result key={id} id={id} /> : <Card><Empty title="Select an email" /></Card>}
      </div>
    </>
  );
}

function Result({ id }: { id: string }) {
  const { api } = useSession();
  const detail = useAsync(() => api.emailDetail(id), [id]);
  return (
    <div className="stack">
      <Query state={detail}>{({ email, analysis }) => !analysis ? <Card><Empty title="This email has not been analysed">Open it in the Inbox to reprocess it.</Empty></Card> : (
        <>
          <Card title={email.subject || "(no subject)"} actions={<a className="btn small" href={href("inbox", id)}>Open email</a>}>
            {analysis.is_mock && <Alert tone="info"><strong>Mock AI.</strong> Deterministic English keyword rules, not a language model.</Alert>}
            {analysis.fallback_reason && <Alert tone="warn">The configured provider failed and the mock was used: {analysis.fallback_reason}</Alert>}
            <dl className="facts">
              <div><dt>Classification</dt><dd>{label(analysis.category)}</dd></div>
              <div><dt>Priority</dt><dd><PriorityBadge value={analysis.priority} /></dd></div>
              <div><dt>Sentiment</dt><dd>{label(analysis.sentiment)}</dd></div>
              <div><dt>Intent</dt><dd>{label(analysis.intent)}</dd></div>
              <div><dt>Confidence score</dt><dd>{analysis.confidence.toFixed(2)}{analysis.is_mock && <small className="muted"> (score ratio, not a probability)</small>}</dd></div>
              <div><dt>Provider</dt><dd>{analysis.provider} / {analysis.model}</dd></div>
            </dl>
            <h3>Summary</h3><p>{analysis.summary}</p>
          </Card>
          <div className="grid two">
            <Card title="Extracted entities">{analysis.entities.length === 0 ? <Empty title="None found" /> : <div className="scroll"><table><thead><tr><th>Type</th><th>Value</th></tr></thead><tbody>{analysis.entities.map((e, i) => <tr key={i}><td>{label(e.type)}</td><td>{e.value}</td></tr>)}</tbody></table></div>}</Card>
            <Card title="Detected tasks">{analysis.tasks.length === 0 ? <Empty title="None found" /> : <ul>{analysis.tasks.map((t, i) => <li key={i}>{t.description}</li>)}</ul>}</Card>
            <Card title="Deadlines">{analysis.deadlines.length === 0 ? <Empty title="None found" /> : <ul>{analysis.deadlines.map((d, i) => <li key={i}>“{d.phrase}” → {d.due_at ? dateTime(d.due_at) : <Badge tone="warn">Date not resolved</Badge>}</li>)}</ul>}</Card>
            <Card title="Meeting request">{!analysis.meeting ? <Empty title="No meeting request detected" /> : <><p>“{analysis.meeting.evidence}”</p><p className="muted">Proposed time: {analysis.meeting.when_phrase ?? "not stated"}</p></>}</Card>
          </div>
        </>
      )}</Query>
    </div>
  );
}
