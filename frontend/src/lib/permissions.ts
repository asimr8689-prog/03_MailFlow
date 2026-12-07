import type { Role } from "../api/types";

export type Permission = "read" | "ingest" | "draft" | "followup" | "approve" | "send" | "audit" | "admin";

// Copy of ROLE_PERMISSIONS in mailflow/core/security.py (a test compares them).
// Only used to hide controls; the server enforces every permission.
export const ROLE_PERMISSIONS: Record<Role, Permission[]> = {
  viewer: ["read"],
  agent: ["read", "ingest", "draft", "followup"],
  reviewer: ["read", "ingest", "draft", "followup", "approve", "send"],
  admin: ["read", "ingest", "draft", "followup", "approve", "send", "audit", "admin"],
};

export const can = (role: Role, permission: Permission): boolean => ROLE_PERMISSIONS[role]?.includes(permission) ?? false;
