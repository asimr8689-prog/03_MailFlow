import type { Draft } from "../api/types";
import { can } from "./permissions";
import type { Role } from "../api/types";

export interface DraftActions { edit: boolean; approve: boolean; reject: boolean; cancel: boolean; send: boolean; resolve: boolean }

/** Which controls to offer, following the status sets in MailFlowService. */
export function draftActions(draft: Draft, role: Role): DraftActions {
  const editable = ["pending_approval", "approved", "rejected"].includes(draft.status);
  return {
    edit: editable && can(role, "draft"),
    approve: draft.status === "pending_approval" && can(role, "approve"),
    reject: ["pending_approval", "approved"].includes(draft.status) && can(role, "approve"),
    cancel: editable && can(role, "draft"),
    send: draft.status === "approved" && can(role, "send"),
    resolve: ["send_uncertain", "sending"].includes(draft.status) && can(role, "admin"),
  };
}

/** Why approval is not possible right now, or null if it is. */
export function approvalBlocker(draft: Draft, dirty: boolean, acknowledged: boolean): string | null {
  if (dirty) return "Save or discard your edits first, so you approve exactly what is stored.";
  if (draft.warnings.includes("unfilled_placeholder")) return "Fill in all placeholders before approval.";
  if (draft.warnings.length > 0 && !acknowledged) return "Acknowledge the warnings to approve.";
  return null;
}

export function validateDraft(subject: string, body: string): string | null {
  if (/[\r\n]/.test(subject)) return "The subject cannot contain line breaks.";
  if (subject.length > 500) return "The subject is limited to 500 characters.";
  if (!body.trim()) return "The body cannot be empty.";
  if (body.length > 50000) return "The body is limited to 50,000 characters.";
  return null;
}
