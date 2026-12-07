import { createContext, useContext } from "react";
import type { MailFlowApi } from "../api/client";
import type { Health, Me } from "../api/types";

export interface Preferences { defaultTone: string }
export interface Session { api: MailFlowApi; me: Me; health: Health; baseUrl: string; prefs: Preferences; setPrefs: (p: Preferences) => void; signOut: () => void }

export const SessionContext = createContext<Session | null>(null);
export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("No session");
  return session;
}
