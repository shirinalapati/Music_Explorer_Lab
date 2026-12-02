// Tiny hash router: hash routes survive refresh on static hosts (GitHub Pages has no SPA fallback).
import { useEffect, useState } from "react";

export interface Route {
  path: string; // e.g. "/discover", "/presentation"
  params: URLSearchParams;
  segments: string[];
}

export function parseHash(hash: string = window.location.hash): Route {
  const raw = hash.replace(/^#/, "") || "/";
  const [pathPart, query = ""] = raw.split("?");
  const path = pathPart.startsWith("/") ? pathPart : `/${pathPart}`;
  const segments = path.split("/").filter(Boolean);
  return { path: `/${segments[0] ?? ""}`, params: new URLSearchParams(query), segments };
}

export function buildHash(path: string, params?: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  if (params) for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  const qs = q.toString();
  return `#${path}${qs ? `?${qs}` : ""}`;
}

export function navigate(path: string, params?: Record<string, string | number | boolean | null | undefined>, replace = false) {
  const h = buildHash(path, params);
  if (replace) window.history.replaceState(null, "", h);
  else window.location.hash = h;
  if (replace) window.dispatchEvent(new HashChangeEvent("hashchange"));
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash());
  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}
