import { useCallback, useEffect, useState } from "react";
import { createLiveApi, type MailFlowApi } from "./api/client";
import { Spinner } from "./components/ui";
import { createDemoApi } from "./demo/demoApi";
import { SessionContext, type Preferences } from "./lib/context";
import { href, useRoute } from "./lib/router";
import { load, save } from "./lib/storage";
import { messageOf } from "./lib/useAsync";
import type { Health, Me } from "./api/types";
import { AnalysisPage } from "./pages/Analysis";
import { AnalyticsPage } from "./pages/Analytics";
import { Dashboard } from "./pages/Dashboard";
import { Approvals, Drafts } from "./pages/Drafts";
import { Inbox } from "./pages/Inbox";
import { Rules } from "./pages/Rules";
import { Settings } from "./pages/Settings";
import { SignIn } from "./pages/SignIn";
import { Tasks } from "./pages/Tasks";

const NAV = [
  ["dashboard", "Dashboard"], ["inbox", "Inbox"], ["analysis", "AI Analysis"], ["rules", "Automation Rules"], ["drafts", "Reply Drafts"],
  ["approvals", "Approval Center"], ["tasks", "Follow-up Tasks"], ["analytics", "Analytics"], ["settings", "Settings"],
] as const;

interface Connected { api: MailFlowApi; me: Me; health: Health; baseUrl: string }
interface Saved { mode: "live" | "demo"; url: string; key: string }

async function open(api: MailFlowApi, baseUrl: string): Promise<Connected> {
  const me = await api.me();
  const health = await api.health();
  return { api, me, health, baseUrl };
}

export function App() {
  const [session, setSession] = useState<Connected | null>(null);
  const [restoring, setRestoring] = useState(true);
  const [message, setMessage] = useState("");
  const [prefs, setPrefsState] = useState<Preferences>(() => load("mailflow.prefs", { defaultTone: "professional" }));
  const route = useRoute();

  useEffect(() => {
    const saved = load<Saved | null>("mailflow.session", null);
    if (!saved) return setRestoring(false);
    open(saved.mode === "demo" ? createDemoApi() : createLiveApi(saved.url, saved.key), saved.url)
      .then(setSession, (e) => setMessage(`Could not restore the session: ${messageOf(e)}`))
      .finally(() => setRestoring(false));
  }, []);
  useEffect(() => {
    document.title = `${NAV.find(([p]) => p === route.page)?.[1] ?? "MailFlow"} · MailFlow`;
  }, [route.page]);

  const signOut = useCallback(() => { save("mailflow.session", null); setSession(null); setMessage(""); }, []);

  if (restoring) return <Spinner text="Connecting…" />;
  if (!session) {
    return (
      <SignIn initialUrl={load<Saved | null>("mailflow.session", null)?.url ?? ""} message={message}
        onConnect={async (api, url, key) => { const next = await open(api, url); save("mailflow.session", { mode: "live", url, key }); setSession(next); }}
        onDemo={async () => { const next = await open(createDemoApi(), ""); save("mailflow.session", { mode: "demo", url: "", key: "" }); setSession(next); }} />
    );
  }
  const pages: Record<string, () => any> = {
    dashboard: () => <Dashboard />, inbox: () => <Inbox id={route.id} />, analysis: () => <AnalysisPage id={route.id} />, rules: () => <Rules />,
    drafts: () => <Drafts id={route.id} />, approvals: () => <Approvals id={route.id} />, tasks: () => <Tasks />, analytics: () => <AnalyticsPage />, settings: () => <Settings />,
  };
  const page = pages[route.page] ?? pages.dashboard!;
  return (
    <SessionContext.Provider value={{ ...session, prefs, setPrefs: (p) => { setPrefsState(p); save("mailflow.prefs", p); }, signOut }}>
      <a className="skip" href="#main" onClick={(e: any) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to content</a>
      <div className="shell">
        <aside>
          <p className="brand">✉ MailFlow</p>
          <nav aria-label="Main">{NAV.map(([key, text]) => <a key={key} href={href(key)} aria-current={route.page === key ? "page" : undefined}>{text}</a>)}</nav>
          <div className="who"><span>{session.me.name} · {session.me.role}</span><button className="btn small" onClick={signOut}>Sign out</button></div>
        </aside>
        <main id="main" tabIndex={-1}>
          {session.api.demo && <div className="demo-banner" role="status"><strong>DEMO DATA</strong> Synthetic snapshot, simulated actions. No server, no AI service, no email is sent.</div>}
          {page()}
        </main>
      </div>
    </SessionContext.Provider>
  );
}
