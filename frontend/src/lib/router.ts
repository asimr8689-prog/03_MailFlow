import { useEffect, useState } from "react";

export interface Route { page: string; id: string }
export const parseHash = (hash: string): Route => {
  const [page = "", id = ""] = hash.replace(/^#\/?/, "").split("/");
  return { page: page || "dashboard", id: decodeURIComponent(id) };
};
export const href = (page: string, id = ""): string => `#/${page}${id ? `/${encodeURIComponent(id)}` : ""}`;
export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(location.hash));
  useEffect(() => {
    const update = () => setRoute(parseHash(location.hash));
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return route;
}
