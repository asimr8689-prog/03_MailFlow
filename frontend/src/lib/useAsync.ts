import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";

export const messageOf = (error: unknown): string =>
  error instanceof ApiError ? (error.status ? `${error.message} (HTTP ${error.status})` : error.message) : error instanceof Error ? error.message : String(error);

export interface Loaded<T> { data: T | undefined; error: string; loading: boolean; reload: () => void }

/** Loads on mount and when deps change. Responses from superseded requests are ignored. */
export function useAsync<T>(task: () => Promise<T>, deps: unknown[]): Loaded<T> {
  const [state, setState] = useState<{ data: T | undefined; error: string; loading: boolean; key: string }>({ data: undefined, error: "", loading: true, key: "" });
  const [tick, setTick] = useState(0);
  const key = JSON.stringify(deps);
  useEffect(() => {
    let live = true;
    // Keep old data while refreshing the same query; drop it when the query itself changes.
    setState((s) => ({ data: s.key === key ? s.data : undefined, error: "", loading: true, key }));
    task().then(
      (data) => live && setState({ data, error: "", loading: false, key }),
      (error) => live && setState({ data: undefined, error: messageOf(error), loading: false, key }),
    );
    return () => { live = false; };
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  const stale = state.key !== key;
  return { data: stale ? undefined : state.data, error: stale ? "" : state.error, loading: stale || state.loading, reload };
}

/** Runs one user action at a time and keeps its outcome for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const run = useCallback(async (action: () => Promise<string | void>) => {
    setBusy(true); setError(""); setNotice("");
    try {
      setNotice((await action()) || "");
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, notice, run };
}
