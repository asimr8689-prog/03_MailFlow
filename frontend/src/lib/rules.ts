import { CATEGORIES, PRIORITIES, SENTIMENTS, TONES, type Rule, type RuleSet } from "../api/types";

// The API exposes rules read-only. This module backs a browser-local workspace whose export
// replaces config/rules.json; its checks follow mailflow/core/rules.py.
export const CHANNELS = ["escalations", "reminders", "finance", "support", "sales"] as const;

export interface WorkspaceRule extends Rule { enabled: boolean }
export interface Workspace { default_queue: string; rules: WorkspaceRule[] }

export interface RuleForm {
  name: string; category: string[]; priority: string[]; sentiment: string; has_meeting: string; has_deadline: string;
  sender_domain: string; flag: string; max_confidence: string;
  queue: string; require_human: boolean; escalate: boolean; notify: string[]; draft_tone: string; follow_up_hours: string; stop: boolean;
}

export const emptyForm = (): RuleForm => ({
  name: "", category: [], priority: [], sentiment: "", has_meeting: "", has_deadline: "", sender_domain: "", flag: "",
  max_confidence: "", queue: "", require_human: true, escalate: false, notify: [], draft_tone: "", follow_up_hours: "", stop: false,
});

export const toWorkspace = (set: RuleSet): Workspace => ({
  default_queue: set.default_queue,
  rules: set.rules.map((rule) => ({ ...structuredClone(rule), enabled: true })),
});

export function toForm(rule: Rule): RuleForm {
  const when = (rule.when ?? {}) as Record<string, any>;
  const then = (rule.then ?? {}) as Record<string, any>;
  const flagText = (v: unknown) => (v === undefined ? "" : String(v));
  return {
    name: rule.name, category: [...(when.category ?? [])], priority: [...(when.priority ?? [])], sentiment: when.sentiment ?? "",
    has_meeting: flagText(when.has_meeting), has_deadline: flagText(when.has_deadline), sender_domain: when.sender_domain ?? "",
    flag: when.flag ?? "", max_confidence: flagText(when.max_confidence), queue: then.queue ?? "",
    require_human: Boolean(then.require_human), escalate: Boolean(then.escalate), notify: [...(then.notify ?? [])],
    draft_tone: then.draft_tone ?? "", follow_up_hours: flagText(then.follow_up_hours), stop: Boolean(rule.stop),
  };
}

export function fromForm(form: RuleForm): Rule {
  const when: Record<string, unknown> = {};
  const then: Record<string, unknown> = {};
  if (form.category.length) when.category = form.category;
  if (form.priority.length) when.priority = form.priority;
  if (form.sentiment) when.sentiment = form.sentiment;
  if (form.has_meeting) when.has_meeting = form.has_meeting === "true";
  if (form.has_deadline) when.has_deadline = form.has_deadline === "true";
  if (form.sender_domain.trim()) when.sender_domain = form.sender_domain.trim().toLowerCase();
  if (form.flag.trim()) when.flag = form.flag.trim();
  if (form.max_confidence.trim()) when.max_confidence = Number(form.max_confidence);
  if (form.queue.trim()) then.queue = form.queue.trim();
  if (form.require_human) then.require_human = true;
  if (form.escalate) then.escalate = true;
  if (form.notify.length) then.notify = form.notify;
  if (form.draft_tone) then.draft_tone = form.draft_tone;
  if (form.follow_up_hours.trim()) then.follow_up_hours = Number(form.follow_up_hours);
  return { name: form.name.trim(), when, then, ...(form.stop ? { stop: true } : {}) };
}

export function validateForm(form: RuleForm, otherNames: string[]): string[] {
  const errors: string[] = [];
  const name = form.name.trim();
  if (!name) errors.push("Every rule needs a name.");
  if (otherNames.includes(name)) errors.push("Another rule already uses this name.");
  const within = (values: string[], allowed: readonly string[]) => values.every((v) => allowed.includes(v));
  if (!within(form.category, CATEGORIES)) errors.push("Unknown category.");
  if (!within(form.priority, PRIORITIES)) errors.push("Unknown priority.");
  if (form.sentiment && !(SENTIMENTS as readonly string[]).includes(form.sentiment)) errors.push("Unknown sentiment.");
  if (form.draft_tone && !(TONES as readonly string[]).includes(form.draft_tone)) errors.push("Unknown tone.");
  if (!within(form.notify, CHANNELS)) errors.push("Unknown notification channel.");
  if (form.max_confidence.trim()) {
    const n = Number(form.max_confidence);
    if (!Number.isFinite(n) || n < 0 || n > 1) errors.push("Maximum confidence must be between 0 and 1.");
  }
  if (form.follow_up_hours.trim()) {
    const n = Number(form.follow_up_hours);
    if (!Number.isFinite(n) || n <= 0) errors.push("Follow-up hours must be a positive number.");
  }
  const rule = fromForm(form);
  if (Object.keys(rule.then ?? {}).length === 0 && !rule.stop) errors.push("Add at least one action.");
  return errors;
}

/** Disabled rules are left out: the backend format has no enabled flag. */
export const exportRules = (workspace: Workspace): RuleSet => ({
  default_queue: workspace.default_queue,
  rules: workspace.rules.filter((r) => r.enabled).map(({ enabled: _enabled, ...rule }) => rule),
});

export function describe(part: Record<string, unknown> | undefined): string[] {
  return Object.entries(part ?? {}).map(([key, value]) => {
    const name = key.replace(/_/g, " ");
    if (value === true) return name;
    if (Array.isArray(value)) return `${name}: ${value.join(", ")}`;
    return `${name}: ${String(value)}`;
  });
}
