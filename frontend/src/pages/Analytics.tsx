import { BarList, Columns, Stat } from "../components/charts";
import { Card, PageHead, Query } from "../components/ui";
import { useSession } from "../lib/context";
import { cost, milliseconds, percent } from "../lib/format";
import { useAsync } from "../lib/useAsync";

export function AnalyticsPage() {
  const { api } = useSession();
  const analytics = useAsync(() => api.analytics(), []);
  return (
    <>
      <PageHead title="Analytics" subtitle="Computed by the server from stored records." actions={<button className="btn" onClick={analytics.reload}>Refresh</button>} />
      <Query state={analytics}>{(a) => (
        <>
          <div className="grid stats">
            <Stat name="Average processing" value={milliseconds(a.average_processing_ms)} hint={a.ai_usage.real_calls === 0 ? "mock AI, not model latency" : undefined} />
            <Stat name="Approval rate" value={percent(a.drafts.approval_rate)} hint={`${a.drafts.approval_decisions} approved · ${a.drafts.rejection_decisions} rejected`} />
            <Stat name="Drafts" value={a.drafts.total} />
            <Stat name="Replies sent" value={a.drafts.sent} />
          </div>
          <div className="grid two">
            <Card title="Email volume by day (latest 14)"><Columns title="Emails per day" data={a.email_volume.by_day} /></Card>
            <Card title="Drafts by status"><BarList title="Drafts by status" data={a.drafts.by_status} /></Card>
            <Card title="Categories"><BarList title="Categories" data={a.categories} /></Card>
            <Card title="Priorities"><BarList title="Priorities" data={a.priorities} /></Card>
            <Card title="Follow-ups"><BarList title="Follow-ups" data={a.follow_ups} /></Card>
            <Card title="AI usage">
              <dl className="facts">
                <div><dt>Mock calls</dt><dd>{a.ai_usage.mock_calls}</dd></div>
                <div><dt>External provider calls</dt><dd>{a.ai_usage.real_calls}</dd></div>
                <div><dt>Failed calls</dt><dd>{a.ai_usage.failed_calls}</dd></div>
                <div><dt>Tokens in / out</dt><dd>{a.ai_usage.input_tokens} / {a.ai_usage.output_tokens}</dd></div>
                <div><dt>Estimated cost</dt><dd>{cost(a.ai_usage.estimated_cost_usd)}</dd></div>
                <div><dt>Calls without cost data</dt><dd>{a.ai_usage.calls_without_cost_data}</dd></div>
              </dl>
            </Card>
          </div>
        </>
      )}</Query>
    </>
  );
}
