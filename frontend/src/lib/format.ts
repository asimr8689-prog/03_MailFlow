export const label = (value: string): string => {
  const text = value.replace(/[_.-]+/g, " ").trim();
  return text ? text[0]!.toUpperCase() + text.slice(1) : "—";
};

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Unknown values are reported as unknown, never as zero. */
export const percent = (ratio: number | null): string => (ratio === null ? "n/a" : `${Math.round(ratio * 100)}%`);
export const cost = (usd: number | null): string => (usd === null ? "not available" : `$${usd.toFixed(4)}`);
export const milliseconds = (ms: number | null): string => (ms === null ? "n/a" : `${ms < 10 ? ms.toFixed(2) : Math.round(ms)} ms`);
export const bytes = (size: number): string => (size < 1024 ? `${size} B` : size < 1048576 ? `${(size / 1024).toFixed(1)} KB` : `${(size / 1048576).toFixed(1)} MB`);

export function warningText(warning: string): string {
  if (warning === "unfilled_placeholder") return "Unfilled placeholder: fill it in before approval";
  const [kind, ...rest] = warning.split(":");
  const detail = rest.join(":");
  if (kind === "commitment") return `Makes a commitment: ${label(detail).toLowerCase()}`;
  if (kind === "unsupported_detail") return `Detail not found in the source email: “${detail}”`;
  return label(warning);
}
