import type {
  Analytics, AuditEvent, Draft, Email, EmailDetail, EmailFilters, EmailPage, FollowUp, FollowUpRow,
  Health, ImportSummary, IngestResult, Me, Queues, RuleSet, SendRecord, SweepResult, Tone,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

/** One method per route in mailflow/api/routes.py. The demo client implements the same shape. */
export interface MailFlowApi {
  readonly demo: boolean;
  health(): Promise<Health>;
  me(): Promise<Me>;
  importSamples(): Promise<ImportSummary>;
  importEml(raw: Blob): Promise<IngestResult>;
  listEmails(filters: EmailFilters, limit: number, offset: number): Promise<EmailPage>;
  emailDetail(id: string): Promise<EmailDetail>;
  reprocess(id: string): Promise<Email>;
  createDraft(emailId: string, tone: Tone): Promise<Draft>;
  listDrafts(status?: string): Promise<Draft[]>;
  getDraft(id: string): Promise<Draft>;
  editDraft(id: string, version: number, change: { subject?: string; body?: string }): Promise<Draft>;
  approveDraft(id: string, version: number, acknowledge: boolean): Promise<Draft>;
  rejectDraft(id: string, version: number, reason: string): Promise<Draft>;
  cancelDraft(id: string, version: number, reason: string): Promise<Draft>;
  sendDraft(id: string): Promise<SendRecord>;
  resolveSend(id: string, delivered: boolean): Promise<Draft>;
  listFollowUps(state?: string): Promise<FollowUpRow[]>;
  createFollowUp(emailId: string, title: string, dueAt: string): Promise<FollowUp>;
  sweep(): Promise<SweepResult>;
  completeFollowUp(id: string): Promise<FollowUp>;
  cancelFollowUp(id: string): Promise<FollowUp>;
  queues(): Promise<Queues>;
  rules(): Promise<RuleSet>;
  audit(entityId?: string): Promise<AuditEvent[]>;
  analytics(): Promise<Analytics>;
}

export function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** The API returns {error, detail} for domain errors and {detail} for FastAPI/limit errors. */
export function toApiError(status: number, payload: unknown): ApiError {
  const body = (payload && typeof payload === "object" ? payload : {}) as { error?: unknown; detail?: unknown };
  let message = `Request failed (HTTP ${status})`;
  if (typeof body.detail === "string") message = body.detail;
  else if (Array.isArray(body.detail)) {
    message = body.detail
      .map((item: { loc?: unknown[]; msg?: string }) => `${(item.loc ?? []).filter((p) => p !== "body").join(".")}: ${item.msg ?? "invalid"}`)
      .join("; ");
  }
  return new ApiError(status, typeof body.error === "string" ? body.error : "HttpError", message);
}

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

export function createLiveApi(baseUrl: string, apiKey: string, fetcher: FetchLike = (u, i) => fetch(u, i)): MailFlowApi {
  const root = baseUrl.replace(/\/+$/, "");

  async function request<T>(method: string, path: string, body?: unknown, raw?: Blob): Promise<T> {
    const headers: Record<string, string> = { "X-API-Key": apiKey };
    if (raw) headers["Content-Type"] = "message/rfc822";
    else if (body !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      // No automatic retries anywhere: a repeated POST (above all /send) must be a human decision.
      response = await fetcher(root + path, { method, headers, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)) });
    } catch {
      throw new ApiError(0, "NetworkError", `Could not reach the API at ${root}. Check that it is running and that CORS allows this origin.`);
    }
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      if (response.ok) throw new ApiError(response.status, "BadResponse", "The API returned a response that is not JSON.");
    }
    if (!response.ok) throw toApiError(response.status, payload);
    return payload as T;
  }

  const v1 = "/api/v1";
  const id = encodeURIComponent;
  return {
    demo: false,
    health: () => request("GET", "/health"),
    me: () => request("GET", `${v1}/me`),
    importSamples: () => request("POST", `${v1}/emails/import-samples`),
    importEml: (raw) => request("POST", `${v1}/emails/import-eml`, undefined, raw),
    listEmails: (filters, limit, offset) => request("GET", `${v1}/emails${query({ ...filters, limit, offset })}`),
    emailDetail: (e) => request("GET", `${v1}/emails/${id(e)}`),
    reprocess: (e) => request("POST", `${v1}/emails/${id(e)}/reprocess`),
    createDraft: (e, tone) => request("POST", `${v1}/emails/${id(e)}/drafts`, { tone }),
    listDrafts: (status) => request("GET", `${v1}/drafts${query({ status })}`),
    getDraft: (d) => request("GET", `${v1}/drafts/${id(d)}`),
    editDraft: (d, version, change) => request("PATCH", `${v1}/drafts/${id(d)}`, { version, ...change }),
    approveDraft: (d, version, acknowledge) => request("POST", `${v1}/drafts/${id(d)}/approve`, { version, acknowledge_warnings: acknowledge }),
    rejectDraft: (d, version, reason) => request("POST", `${v1}/drafts/${id(d)}/reject`, { version, reason }),
    cancelDraft: (d, version, reason) => request("POST", `${v1}/drafts/${id(d)}/cancel`, { version, reason }),
    sendDraft: (d) => request("POST", `${v1}/drafts/${id(d)}/send`),
    resolveSend: (d, delivered) => request("POST", `${v1}/drafts/${id(d)}/resolve-send`, { delivered }),
    listFollowUps: (state) => request("GET", `${v1}/follow-ups${query({ state })}`),
    createFollowUp: (email_id, title, due_at) => request("POST", `${v1}/follow-ups`, { email_id, title, due_at }),
    sweep: () => request("POST", `${v1}/follow-ups/sweep`),
    completeFollowUp: (f) => request("POST", `${v1}/follow-ups/${id(f)}/complete`),
    cancelFollowUp: (f) => request("POST", `${v1}/follow-ups/${id(f)}/cancel`),
    queues: () => request("GET", `${v1}/queues`),
    rules: () => request("GET", `${v1}/rules`),
    audit: (entity) => request("GET", `${v1}/audit${query({ entity_id: entity })}`),
    analytics: () => request("GET", `${v1}/analytics`),
  };
}
