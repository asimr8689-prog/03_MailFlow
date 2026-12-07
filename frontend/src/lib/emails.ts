import type { MailFlowApi } from "../api/client";
import type { EmailFilters, EmailRow } from "../api/types";

export const PAGE = 200; // server maximum
export const MAX_LOADED = 1000;

/** The API has no text search, so rows are loaded page by page and searched in the browser. */
export async function loadEmails(api: MailFlowApi, filters: EmailFilters = {}): Promise<{ total: number; items: EmailRow[] }> {
  const items: EmailRow[] = [];
  let total = 0;
  do {
    const page = await api.listEmails(filters, PAGE, items.length);
    total = page.total;
    if (page.items.length === 0) break;
    items.push(...page.items);
  } while (items.length < total && items.length < MAX_LOADED);
  return { total, items };
}

export function searchEmails(rows: EmailRow[], text: string): EmailRow[] {
  const terms = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (terms.length === 0) return rows;
  return rows.filter(({ email, analysis }) => {
    const haystack = [email.subject, email.sender, email.sender_name, email.body, analysis?.summary ?? ""].join(" ").toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}
