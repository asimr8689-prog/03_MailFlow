// Single-series magnitude charts: one hue, values printed as text, so colour is never the only cue.
import { label } from "../lib/format";
import { Empty } from "./ui";

export function BarList({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  const max = Math.max(0, ...entries.map(([, v]) => v));
  if (max === 0) return <Empty title="No data yet" />;
  return (
    <ul className="bars" aria-label={title}>
      {entries.map(([name, value]) => (
        <li key={name} title={`${label(name)}: ${value}`}>
          <span className="bar-name">{label(name)}</span>
          <span className="bar-track" aria-hidden="true"><span className="bar-fill" style={{ width: `${(value / max) * 100}%` }} /></span>
          <span className="bar-value">{value}</span>
        </li>
      ))}
    </ul>
  );
}

export function Columns({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).slice(-14);
  const max = Math.max(0, ...entries.map(([, v]) => v));
  if (max === 0) return <Empty title="No data yet" />;
  return (
    <ul className="columns" aria-label={title}>
      {entries.map(([day, value]) => (
        <li key={day} title={`${day}: ${value}`}>
          <span className="col-value">{value}</span>
          <span className="col-track" aria-hidden="true"><span className="col-fill" style={{ height: `${(value / max) * 100}%` }} /></span>
          <span className="col-name">{day.slice(5)}</span>
        </li>
      ))}
    </ul>
  );
}

export function Stat({ name, value, hint, to }: { name: string; value: string | number; hint?: string; to?: string }) {
  const body = <><span className="stat-name">{name}</span><span className="stat-value">{value}</span>{hint && <span className="muted">{hint}</span>}</>;
  return to ? <a className="card stat" href={to}>{body}</a> : <div className="card stat">{body}</div>;
}
