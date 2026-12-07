import { useEffect, useRef, type ReactNode } from "react";
import type { Analysis, Email } from "../api/types";
import { label } from "../lib/format";
import type { Loaded } from "../lib/useAsync";

export function Card({ title, actions, children }: { title?: string; actions?: ReactNode; children?: ReactNode }) {
  return (
    <section className="card">
      {(title || actions) && <header className="card-head">{title && <h2>{title}</h2>}<div className="row">{actions}</div></header>}
      {children}
    </section>
  );
}

export function PageHead({ title, subtitle, actions }: { title: string; subtitle: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1><p className="muted">{subtitle}</p></div>
      <div className="row">{actions}</div>
    </div>
  );
}

export function Badge({ tone = "neutral", children }: { tone?: "neutral" | "info" | "good" | "warn" | "bad"; children?: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

const PRIORITY_TONE = { urgent: "bad", high: "warn", normal: "info", low: "neutral" } as const;
export function PriorityBadge({ value }: { value: string | undefined }) {
  if (!value) return <Badge>Not analysed</Badge>;
  const mark = value === "urgent" ? "▲▲ " : value === "high" ? "▲ " : "";
  return <Badge tone={PRIORITY_TONE[value as keyof typeof PRIORITY_TONE] ?? "neutral"}>{mark}{label(value)}</Badge>;
}

const STATUS_TONE: Record<string, "good" | "warn" | "bad" | "info"> = {
  approved: "info", sent: "good", completed: "good", replied: "good", processed: "info", pending_approval: "warn", pending: "info",
  overdue: "bad", failed: "bad", rejected: "bad", send_uncertain: "bad", sending: "warn",
};
export const StatusBadge = ({ value }: { value: string }) => <Badge tone={STATUS_TONE[value] ?? "neutral"}>{label(value)}</Badge>;

export function EmailBadges({ email, analysis }: { email: Email; analysis: Analysis | null }) {
  return (
    <span className="badges">
      <PriorityBadge value={analysis?.priority} />
      {analysis && <Badge>{label(analysis.category)}</Badge>}
      {email.needs_human && <Badge tone="warn">Needs human</Badge>}
      {email.escalated && <Badge tone="bad">Escalated</Badge>}
      {analysis?.is_mock && <Badge tone="info">Mock AI</Badge>}
    </span>
  );
}

export const Spinner = ({ text = "Loading…" }: { text?: string }) => <div className="state" role="status"><span className="spinner" aria-hidden="true" />{text}</div>;
export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => <div className="state"><strong>{title}</strong>{children && <div className="muted">{children}</div>}</div>;

export function Alert({ tone = "bad", children }: { tone?: "bad" | "warn" | "info" | "good"; children?: ReactNode }) {
  return <div className={`alert alert-${tone}`} role={tone === "bad" ? "alert" : "status"}>{children}</div>;
}

export function Outcome({ error, notice }: { error: string; notice: string }) {
  return <>{error && <Alert>{error}</Alert>}{notice && <Alert tone="good">{notice}</Alert>}</>;
}

/** Loading, error-with-retry and content states for one request. */
export function Query<T>({ state, children }: { state: Loaded<T>; children: (data: T) => ReactNode }) {
  if (state.error) return <Alert>{state.error} <button className="btn small" onClick={state.reload}>Retry</button></Alert>;
  if (state.data === undefined) return <Spinner />;
  return <>{children(state.data)}</>;
}

export function Field({ label: text, hint, children }: { label: string; hint?: string; children?: ReactNode }) {
  return <label className="field"><span>{text}</span>{children}{hint && <small className="muted">{hint}</small>}</label>;
}

export function Select({ label: text, value, onChange, options, all }: { label: string; value: string; onChange: (v: string) => void; options: readonly string[]; all?: string }) {
  return (
    <Field label={text}>
      <select value={value} onChange={(e: any) => onChange(e.target.value)}>
        {all !== undefined && <option value="">{all}</option>}
        {options.map((o) => <option key={o} value={o}>{label(o)}</option>)}
      </select>
    </Field>
  );
}

/** Native modal dialog: focus trapping and Escape come from the browser. */
export function Confirm({ title, confirm, danger, onConfirm, onClose, children }: { title: string; confirm: string; danger?: boolean; onConfirm: () => void; onClose: () => void; children?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}>
      <h2>{title}</h2>
      <div>{children}</div>
      <div className="row end">
        <button className="btn" onClick={onClose} autoFocus>Cancel</button>
        <button className={`btn ${danger ? "danger" : "primary"}`} onClick={() => { onClose(); onConfirm(); }}>{confirm}</button>
      </div>
    </dialog>
  );
}
