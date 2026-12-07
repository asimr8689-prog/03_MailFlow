import { useState } from "react";
import { CATEGORIES, PRIORITIES, SENTIMENTS, TONES, type RuleSet } from "../api/types";
import { Alert, Badge, Card, Confirm, Empty, Field, PageHead, Query, Select } from "../components/ui";
import { useSession } from "../lib/context";
import { CHANNELS, describe, emptyForm, exportRules, fromForm, toForm, toWorkspace, validateForm, type RuleForm, type Workspace } from "../lib/rules";
import { load, save } from "../lib/storage";
import { useAsync } from "../lib/useAsync";

export function Rules() {
  const { api, baseUrl } = useSession();
  const rules = useAsync(() => api.rules(), []);
  return (
    <>
      <PageHead title="Automation Rules" subtitle="Rules run in order. The first match sets queue, tone and follow-up time; other actions accumulate." />
      <Alert tone="warn"><strong>The API can only read rules.</strong> Create, edit and enable/disable work in a draft kept in this browser tab. Nothing changes on the server until the exported file replaces <code>config/rules.json</code> and the API is restarted.</Alert>
      <Query state={rules}>{(server) => <Editor server={server} storageKey={`mailflow.rules.${api.demo ? "demo" : baseUrl}`} />}</Query>
    </>
  );
}

function RuleItem({ rule }: { rule: RuleSet["rules"][number] }) {
  return (
    <div>
      <strong>{rule.name}</strong>
      <span className="muted">When {describe(rule.when).join(" and ") || "always"}</span>
      <span>Then {describe(rule.then).join(" · ") || "nothing"}{rule.stop ? " · stop" : ""}</span>
    </div>
  );
}

function Editor({ server, storageKey }: { server: RuleSet; storageKey: string }) {
  const [workspace, setWorkspace] = useState<Workspace>(() => load(storageKey, toWorkspace(server)));
  const [editing, setEditing] = useState<{ index: number; form: RuleForm } | null>(null);
  const [resetting, setResetting] = useState(false);
  const update = (next: Workspace) => { setWorkspace(next); save(storageKey, next); };
  const changed = JSON.stringify(exportRules(workspace)) !== JSON.stringify(server);
  const json = JSON.stringify(exportRules(workspace), null, 2);
  const move = (index: number, delta: number) => {
    const list = [...workspace.rules];
    const [item] = list.splice(index, 1);
    list.splice(index + delta, 0, item!);
    update({ ...workspace, rules: list });
  };
  const download = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([`${json}\n`], { type: "application/json" }));
    link.download = "rules.json";
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <>
      <Card title="Local draft" actions={<>
        {changed ? <Badge tone="warn">Differs from server</Badge> : <Badge tone="good">Matches server</Badge>}
        <button className="btn small primary" onClick={() => setEditing({ index: -1, form: emptyForm() })}>New rule</button>
        <button className="btn small" onClick={download}>Export rules.json</button>
        <button className="btn small" onClick={() => setResetting(true)}>Reset</button>
      </>}>
        <p className="muted">Default queue: {workspace.default_queue}. Disabled rules are left out of the export.</p>
        {workspace.rules.length === 0 && <Empty title="No rules" />}
        <ol className="list rules">
          {workspace.rules.map((rule, index) => (
            <li key={rule.name} className={rule.enabled ? "" : "off"}>
              <label className="check"><input type="checkbox" checked={rule.enabled} onChange={(e: any) => update({ ...workspace, rules: workspace.rules.map((r, i) => (i === index ? { ...r, enabled: e.target.checked } : r)) })} /><span className="sr">Enable {rule.name}</span>{rule.enabled ? "On" : "Off"}</label>
              <RuleItem rule={rule} />
              <div className="row">
                <button className="btn small" disabled={index === 0} onClick={() => move(index, -1)} aria-label={`Move ${rule.name} up`}>↑</button>
                <button className="btn small" disabled={index === workspace.rules.length - 1} onClick={() => move(index, 1)} aria-label={`Move ${rule.name} down`}>↓</button>
                <button className="btn small" onClick={() => setEditing({ index, form: toForm(rule) })}>Edit</button>
              </div>
            </li>
          ))}
        </ol>
      </Card>
      {editing && (
        <RuleEditor key={editing.index} initial={editing.form} otherNames={workspace.rules.filter((_, i) => i !== editing.index).map((r) => r.name)}
          onCancel={() => setEditing(null)}
          onSave={(form) => {
            const list = [...workspace.rules];
            const rule = { ...fromForm(form), enabled: editing.index < 0 ? true : list[editing.index]!.enabled };
            if (editing.index < 0) list.push(rule); else list[editing.index] = rule;
            update({ ...workspace, rules: list });
            setEditing(null);
          }} />
      )}
      <Card title="Export preview"><details><summary>Show JSON</summary><pre className="code">{json}</pre></details></Card>
      <Card title="Active on the server (read-only)"><ol className="list">{server.rules.map((r) => <li key={r.name}><RuleItem rule={r} /></li>)}</ol></Card>
      {resetting && <Confirm title="Discard the local draft?" confirm="Discard draft" danger onClose={() => setResetting(false)} onConfirm={() => { save(storageKey, null); setWorkspace(toWorkspace(server)); setEditing(null); }}><p>The draft is replaced with the server's rules.</p></Confirm>}
    </>
  );
}

function Checks({ legend, options, value, onChange }: { legend: string; options: readonly string[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset><legend>{legend}</legend>
      <div className="row wrap">{options.map((o) => <label key={o} className="check"><input type="checkbox" checked={value.includes(o)} onChange={(e: any) => onChange(e.target.checked ? [...value, o] : value.filter((v) => v !== o))} />{o}</label>)}</div>
    </fieldset>
  );
}

function RuleEditor({ initial, otherNames, onSave, onCancel }: { initial: RuleForm; otherNames: string[]; onSave: (f: RuleForm) => void; onCancel: () => void }) {
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState<string[]>([]);
  const set = (key: keyof RuleForm) => (value: unknown) => setForm({ ...form, [key]: value });
  const input = (key: keyof RuleForm, text: string, extra: Record<string, unknown> = {}) => <Field label={text}><input value={form[key] as string} onChange={(e: any) => set(key)(e.target.value)} {...extra} /></Field>;
  const bool = (key: keyof RuleForm, text: string) => <label className="check"><input type="checkbox" checked={form[key] as boolean} onChange={(e: any) => set(key)(e.target.checked)} />{text}</label>;
  const tri = (key: "has_meeting" | "has_deadline", text: string) => <Field label={text}><select value={form[key]} onChange={(e: any) => set(key)(e.target.value)}><option value="">Any</option><option value="true">Yes</option><option value="false">No</option></select></Field>;
  return (
    <Card title={initial.name ? `Edit ${initial.name}` : "New rule"}>
      <form noValidate onSubmit={(e: any) => { e.preventDefault(); const found = validateForm(form, otherNames); setErrors(found); if (found.length === 0) onSave(form); }}>
        {input("name", "Rule name")}
        <h3>Conditions (all must match)</h3>
        <Checks legend="Category" options={CATEGORIES} value={form.category} onChange={set("category")} />
        <Checks legend="Priority" options={PRIORITIES} value={form.priority} onChange={set("priority")} />
        <div className="filters">
          <Select label="Sentiment" value={form.sentiment} onChange={set("sentiment")} options={SENTIMENTS} all="Any" />
          {tri("has_meeting", "Has meeting request")}{tri("has_deadline", "Has deadline")}
          {input("sender_domain", "Sender domain")}{input("flag", "Safety flag", { placeholder: "blocked_attachment" })}
          {input("max_confidence", "Max confidence (0–1)", { inputMode: "decimal" })}
        </div>
        <h3>Actions</h3>
        <div className="filters">
          {input("queue", "Queue")}
          <Select label="Draft tone" value={form.draft_tone} onChange={set("draft_tone")} options={TONES} all="No draft" />
          {input("follow_up_hours", "Follow-up after (hours)", { inputMode: "decimal" })}
        </div>
        <Checks legend="Notify" options={CHANNELS} value={form.notify} onChange={set("notify")} />
        <div className="row wrap">{bool("require_human", "Require a human")}{bool("escalate", "Escalate")}{bool("stop", "Stop evaluating later rules")}</div>
        <p className="muted">There is no auto-send or delete action.</p>
        {errors.length > 0 && <Alert><ul>{errors.map((e) => <li key={e}>{e}</li>)}</ul></Alert>}
        <div className="row end"><button type="button" className="btn" onClick={onCancel}>Cancel</button><button className="btn primary">Save to draft</button></div>
      </form>
    </Card>
  );
}
