// App state shared by Discover, Explore and Presentation mode. Persisted in the URL (shareable,
// survives refresh) and sessionStorage (restored when returning from the slides).
import { useSyncExternalStore } from "react";

export interface AppState {
  seeds: number[];
  variety: number; // 0..1
  differentArtists: boolean;
  selected: number | null;
  submitted: boolean;
}

const SKEY = "music-explorer.state.v1";
const HKEY = "music-explorer.hidden.v1";
const DKEY = "music-explorer.deck-return.v1";

const initial: AppState = { seeds: [], variety: 0, differentArtists: false, selected: null, submitted: false };

function fromParams(p: URLSearchParams): Partial<AppState> | null {
  if (!p.has("s")) return null;
  const seeds = (p.get("s") ?? "").split(",").map(Number).filter((x) => Number.isInteger(x) && x >= 0).slice(0, 5);
  return {
    seeds,
    variety: Math.max(0, Math.min(1, Number(p.get("v") ?? 0) || 0)),
    differentArtists: p.get("da") === "1",
    selected: p.has("sel") ? Number(p.get("sel")) : null,
    submitted: p.get("go") === "1" && seeds.length > 0,
  };
}

function load(): AppState {
  try {
    const hash = window.location.hash;
    const q = hash.includes("?") ? new URLSearchParams(hash.split("?")[1]) : new URLSearchParams();
    const fp = fromParams(q);
    if (fp) return { ...initial, ...fp };
    const s = sessionStorage.getItem(SKEY);
    if (s) return { ...initial, ...JSON.parse(s) };
  } catch {
    /* ignore */
  }
  return { ...initial };
}

let state: AppState = load();
const listeners = new Set<() => void>();

export function getState() {
  return state;
}

function unchanged(s: AppState, p: Partial<AppState>): boolean {
  return (Object.keys(p) as (keyof AppState)[]).every((k) => {
    const a = s[k], b = p[k];
    if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => x === b[i]);
    return a === b;
  });
}

export function setState(patch: Partial<AppState> | ((s: AppState) => Partial<AppState>)) {
  const p = typeof patch === "function" ? patch(state) : patch;
  // No-op patches must not notify: the URL <-> state sync (Discover/Explore write the URL, App reads it
  // back) would otherwise loop forever, because parsing the URL always yields a fresh seeds array.
  if (unchanged(state, p)) return;
  state = { ...state, ...p };
  try {
    sessionStorage.setItem(SKEY, JSON.stringify(state));
  } catch {
    /* storage may be unavailable */
  }
  listeners.forEach((l) => l());
}

export function replaceFromParams(p: URLSearchParams) {
  const fp = fromParams(p);
  if (fp) setState(fp);
}

export function stateParams(s: AppState = state): Record<string, string | number | null> {
  return {
    s: s.seeds.length ? s.seeds.join(",") : null,
    v: s.variety ? s.variety.toFixed(2) : null,
    da: s.differentArtists ? 1 : null,
    sel: s.selected,
    go: s.submitted ? 1 : null,
  };
}

export function useAppState(): AppState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

// ------------------------------------------------------------------ browser-local hidden list
export interface HiddenItem {
  idx: number;
  title: string;
  artist: string;
  version: string;
}
let hidden: HiddenItem[] = (() => {
  try {
    return JSON.parse(localStorage.getItem(HKEY) ?? "[]");
  } catch {
    return [];
  }
})();
const hiddenListeners = new Set<() => void>();
function saveHidden() {
  try {
    localStorage.setItem(HKEY, JSON.stringify(hidden));
  } catch {
    /* ignore */
  }
  hiddenListeners.forEach((l) => l());
}
export function hideSong(item: HiddenItem) {
  if (!hidden.some((h) => h.idx === item.idx)) {
    hidden = [...hidden, item];
    saveHidden();
  }
}
export function unhideSong(idx: number) {
  hidden = hidden.filter((h) => h.idx !== idx);
  saveHidden();
}
export function clearHidden() {
  hidden = [];
  saveHidden();
}
export function useHidden(): HiddenItem[] {
  return useSyncExternalStore(
    (l) => {
      hiddenListeners.add(l);
      return () => hiddenListeners.delete(l);
    },
    () => hidden,
  );
}

// ------------------------------------------------------------------ presentation round-trip
export interface DeckReturn {
  slide: number;
  at: number;
}
export function setDeckReturn(slide: number) {
  try {
    sessionStorage.setItem(DKEY, JSON.stringify({ slide, at: Date.now() }));
  } catch {
    /* ignore */
  }
}
export function getDeckReturn(): DeckReturn | null {
  try {
    const v = sessionStorage.getItem(DKEY);
    return v ? (JSON.parse(v) as DeckReturn) : null;
  } catch {
    return null;
  }
}
export function clearDeckReturn() {
  try {
    sessionStorage.removeItem(DKEY);
  } catch {
    /* ignore */
  }
}
