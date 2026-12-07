// Mirrors mailflow/core/models.py, core/analytics.py and api/routes.py.
// Hand-written: /openapi.json could not be generated (FastAPI unavailable in this environment).

export const CATEGORIES = ["inquiry", "support", "sales", "complaint", "invoice", "meeting", "spam", "other"] as const;
export const PRIORITIES = ["low", "normal", "high", "urgent"] as const;
export const SENTIMENTS = ["positive", "neutral", "negative"] as const;
export const TONES = ["professional", "friendly", "concise", "formal"] as const;
export const EMAIL_STATUSES = ["received", "processed", "replied", "failed"] as const;
export const DRAFT_STATUSES = ["pending_approval", "approved", "rejected", "cancelled", "sending", "sent", "send_uncertain"] as const;
export const FOLLOW_UP_STATES = ["pending", "overdue", "completed", "cancelled"] as const;

export type Category = (typeof CATEGORIES)[number];
export type Priority = (typeof PRIORITIES)[number];
export type Tone = (typeof TONES)[number];
export type DraftStatus = (typeof DRAFT_STATUSES)[number];
export type FollowUpState = (typeof FOLLOW_UP_STATES)[number];
export type Role = "viewer" | "agent" | "reviewer" | "admin";

export interface Base { id: string; created_at: string; version: number }

export interface Attachment { filename: string; content_type: string; size: number; allowed: boolean; reason: string }

export interface Email extends Base {
  dedupe_key: string; message_id: string; thread_id: string; sender: string; sender_name: string;
  recipients: string[]; subject: string; body: string; attachments: Attachment[]; flags: string[];
  sent_at: string; received_at: string; source: string; status: string; queue: string;
  needs_human: boolean; human_reasons: string[]; escalated: boolean; processing_ms: number | null;
}

export interface Analysis extends Base {
  email_id: string; category: Category; priority: Priority; sentiment: string; intent: string;
  confidence: number; summary: string;
  entities: { type: string; value: string }[];
  tasks: { description: string }[];
  deadlines: { phrase: string; due_at: string | null }[];
  meeting: { evidence: string; when_phrase: string | null } | null;
  provider: string; model: string; is_mock: boolean; fallback_reason: string;
}

export interface Draft extends Base {
  email_id: string; to_address: string; subject: string; body: string; tone: Tone; status: DraftStatus;
  warnings: string[]; provider: string; model: string; is_mock: boolean; edited: boolean;
  approved_by: string; approved_hash: string; decided_at: string | null; decision_note: string;
}

export interface SendRecord extends Base {
  draft_id: string; email_id: string; fingerprint: string; status: string; transport: string;
  external_id: string; error: string; sent_at: string | null;
}

export interface FollowUp extends Base {
  email_id: string; dedupe_key: string; kind: string; title: string; due_at: string; status: string;
  reminded_at: string | null; completed_at: string | null;
}
export type FollowUpRow = FollowUp & { state: FollowUpState };

export interface AuditEvent extends Base {
  actor: string; action: string; entity_type: string; entity_id: string; details: Record<string, unknown>;
}

export interface Rule { name: string; when?: Record<string, unknown>; then?: Record<string, unknown>; stop?: boolean }
export interface RuleSet { default_queue: string; rules: Rule[] }
export type Queues = Record<string, { open: number; needs_human: number; escalated: number }>;

export interface Analytics {
  email_volume: { total: number; by_day: Record<string, number>; needs_human: number; escalated: number };
  categories: Record<string, number>;
  priorities: Record<string, number>;
  average_processing_ms: number | null;
  drafts: { total: number; by_status: Record<string, number>; approval_decisions: number; rejection_decisions: number; approval_rate: number | null; sent: number };
  follow_ups: { pending: number; overdue: number; completed: number };
  ai_usage: { mock_calls: number; real_calls: number; failed_calls: number; input_tokens: number; output_tokens: number; estimated_cost_usd: number | null; calls_without_cost_data: number };
}

export interface Me { name: string; role: Role }
export interface Health { status: string; version: string }
export interface EmailRow { email: Email; analysis: Analysis | null }
export interface EmailPage { total: number; items: EmailRow[] }
export interface EmailDetail { email: Email; analysis: Analysis | null; drafts: Draft[]; follow_ups: FollowUp[]; history: Email[] }
export interface IngestResult { duplicate: boolean; email: Email }
export interface ImportSummary { ingested: number; duplicates: number; errors: { item: unknown; error: string }[] }
export interface SweepResult { reminded: number; escalated: number }
export interface EmailFilters { category?: string; priority?: string; queue?: string; status?: string; needs_human?: boolean }
