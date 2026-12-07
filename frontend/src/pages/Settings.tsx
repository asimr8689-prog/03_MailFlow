import { TONES } from "../api/types";
import { Alert, Badge, Card, PageHead, Query, Select } from "../components/ui";
import { useSession } from "../lib/context";
import { ROLE_PERMISSIONS } from "../lib/permissions";
import { useAsync } from "../lib/useAsync";

const SERVER_SETTINGS = [
  ["AI provider", "MAILFLOW_AI_PROVIDER, LLM_*"],
  ["Outbound sender", "MAILFLOW_SENDER, MAILFLOW_SENDING_ENABLED, SMTP_*"],
  ["Mailbox sync", "MAILFLOW_INGEST_ADAPTER, IMAP_*, GMAIL_*"],
  ["Notifications", "MAILFLOW_WEBHOOK_URL"],
  ["Rules and signature", "MAILFLOW_RULES_PATH, MAILFLOW_SIGNATURE"],
] as const;

export function Settings() {
  const { api, me, health, baseUrl, prefs, setPrefs, signOut } = useSession();
  const usage = useAsync(async () => (await api.analytics()).ai_usage, []);
  return (
    <>
      <PageHead title="Settings" subtitle="Connection, observed provider activity and preferences. Credentials are never shown." />
      <div className="grid two">
        <Card title="Connection">
          <dl className="facts">
            <div><dt>Mode</dt><dd>{api.demo ? <Badge tone="warn">Demo data</Badge> : <Badge tone="good">Live API</Badge>}</dd></div>
            <div><dt>API</dt><dd>{api.demo ? "none" : baseUrl}</dd></div>
            <div><dt>API version</dt><dd>{health.version}</dd></div>
            <div><dt>Signed in as</dt><dd>{me.name} ({me.role})</dd></div>
            <div><dt>Permissions</dt><dd>{ROLE_PERMISSIONS[me.role].join(", ")}</dd></div>
          </dl>
          <button className="btn" onClick={signOut}>Sign out</button>
        </Card>
        <Card title="Observed AI activity">
          <Query state={usage}>{(u) => (
            <>
              <p>{u.mock_calls} mock call(s), {u.real_calls} external call(s), {u.failed_calls} failed.</p>
              <p className="muted">This is history, not a configuration check. It does not show that a provider is reachable now.</p>
            </>
          )}</Query>
        </Card>
      </div>
      <Card title="Provider configuration status">
        <Alert tone="info">The API has no configuration endpoint, so status cannot be reported. These are set in the server environment.</Alert>
        <div className="scroll"><table><thead><tr><th>Area</th><th>Status</th><th>Environment variables (names only)</th></tr></thead>
          <tbody>{SERVER_SETTINGS.map(([area, vars]) => <tr key={area}><td>{area}</td><td><Badge>Not reported by API</Badge></td><td><code>{vars}</code></td></tr>)}</tbody></table></div>
      </Card>
      <Card title="Automation preferences">
        <p>Replies always require approval, and sending always requires a separate confirmation. The API has no auto-send action.</p>
        <Select label="Default tone for new drafts (this browser tab)" value={prefs.defaultTone} onChange={(defaultTone) => setPrefs({ defaultTone })} options={TONES} />
        <p className="muted">Routing behaviour is controlled by the automation rules.</p>
      </Card>
    </>
  );
}
