import { useState } from "react";
import { createLiveApi, type MailFlowApi } from "../api/client";
import { Alert, Field } from "../components/ui";
import { validateConnection } from "../lib/connection";
import { useAction } from "../lib/useAsync";

declare const __API_URL__: string;

export function SignIn({ initialUrl, message, onConnect, onDemo }: { initialUrl: string; message: string; onConnect: (api: MailFlowApi, url: string, key: string) => Promise<void>; onDemo: () => Promise<void> }) {
  const [url, setUrl] = useState(initialUrl || __API_URL__);
  const [key, setKey] = useState("");
  const action = useAction();
  return (
    <main className="signin">
      <div className="card">
        <p className="brand">✉ MailFlow</p>
        <h1>Sign in</h1>
        <p className="muted">Use an API key created on the server with <code>python -m mailflow.keygen</code>.</p>
        {message && <Alert tone="warn">{message}</Alert>}
        <form noValidate onSubmit={(e: any) => {
          e.preventDefault();
          action.run(async () => {
            const problem = validateConnection(url, key);
            if (problem) throw new Error(problem);
            await onConnect(createLiveApi(url.trim(), key.trim()), url.trim(), key.trim());
          });
        }}>
          <Field label="API address"><input value={url} onChange={(e: any) => setUrl(e.target.value)} inputMode="url" /></Field>
          <Field label="API key" hint="Kept in this browser tab only (sessionStorage)."><input type="password" autoComplete="off" value={key} onChange={(e: any) => setKey(e.target.value)} /></Field>
          {action.error && <Alert>{action.error}</Alert>}
          <button className="btn primary block" disabled={action.busy}>{action.busy ? "Checking…" : "Connect"}</button>
        </form>
        <hr />
        <button className="btn block" onClick={() => action.run(onDemo)}>Explore with demo data</button>
        <p className="muted">Demo mode uses a bundled snapshot of synthetic samples. It contacts no server and sends nothing.</p>
      </div>
    </main>
  );
}
