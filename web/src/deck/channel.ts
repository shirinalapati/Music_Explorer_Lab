// Cross-window sync for the audience and presenter views. BroadcastChannel when available,
// localStorage "storage" events otherwise; a single window works without either.
const NAME = "music-explorer-deck";

export type DeckMsg =
  | { type: "goto"; slide: number }
  | { type: "state"; slide: number }
  | { type: "hello" };

type Wire = DeckMsg & { from: string; t: number };

export interface DeckChannel {
  post: (m: DeckMsg) => void;
  close: () => void;
}

export function openChannel(onMsg: (m: DeckMsg) => void): DeckChannel {
  const id = Math.random().toString(36).slice(2);
  let bc: BroadcastChannel | null = null;
  const accept = (w: Wire | null) => {
    if (w && w.from !== id) onMsg(w);
  };
  try {
    bc = new BroadcastChannel(NAME);
    bc.onmessage = (e: MessageEvent<Wire>) => accept(e.data);
  } catch {
    bc = null;
  }
  const onStorage = (e: StorageEvent) => {
    if (e.key !== NAME || !e.newValue) return;
    try {
      accept(JSON.parse(e.newValue) as Wire);
    } catch {
      /* ignore malformed */
    }
  };
  if (!bc) window.addEventListener("storage", onStorage);
  return {
    post(m) {
      const w: Wire = { ...m, from: id, t: Date.now() };
      try {
        if (bc) bc.postMessage(w);
        else localStorage.setItem(NAME, JSON.stringify(w));
      } catch {
        /* single-window fallback: nothing to sync */
      }
    },
    close() {
      bc?.close();
      window.removeEventListener("storage", onStorage);
    },
  };
}

/** True when the keyboard event comes from a text field, so slide keys must not fire. */
export function isTypingTarget(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null;
  if (!el || !el.tagName) return false;
  const tag = el.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable) return true;
  if (tag === "INPUT") {
    const type = (el as HTMLInputElement).type;
    return !["checkbox", "radio", "button", "submit", "reset", "range"].includes(type);
  }
  return el.getAttribute?.("role") === "combobox";
}

export type DeckAction = "next" | "prev" | "first" | "last" | "overview" | "fullscreen" | "presenter";

/** Maps a keydown to a deck action; returns null for keys the deck must leave alone. */
export function deckKey(e: Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "altKey" | "target" | "defaultPrevented">): DeckAction | null {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return null;
  if (isTypingTarget(e.target)) return null;
  const el = e.target as HTMLElement | null;
  const onControl = !!el && (el.tagName === "BUTTON" || el.tagName === "A");
  switch (e.key) {
    case "ArrowRight":
    case "ArrowDown":
    case "PageDown":
      return "next";
    case " ":
      return onControl ? null : "next";
    case "ArrowLeft":
    case "ArrowUp":
    case "PageUp":
      return "prev";
    case "Home":
      return "first";
    case "End":
      return "last";
    case "Escape":
      return "overview";
    case "f":
    case "F":
      return "fullscreen";
    case "p":
    case "P":
      return "presenter";
    default:
      return null;
  }
}

export function toggleFullscreen() {
  const d = document as Document & { webkitFullscreenElement?: Element; webkitExitFullscreen?: () => void };
  const el = document.documentElement as HTMLElement & { webkitRequestFullscreen?: () => void };
  if (document.fullscreenElement || d.webkitFullscreenElement) {
    (document.exitFullscreen?.bind(document) ?? d.webkitExitFullscreen)?.();
  } else {
    (el.requestFullscreen?.bind(el) ?? el.webkitRequestFullscreen)?.();
  }
}

// Presenter timer survives a refresh of the presenter window.
const TKEY = "music-explorer.deck-timer.v1";
export interface TimerState {
  startedAt: number | null; // epoch ms when (re)started; null = paused
  accumulated: number; // ms counted before the last start
}
export function loadTimer(): TimerState {
  try {
    const v = localStorage.getItem(TKEY);
    if (v) return JSON.parse(v) as TimerState;
  } catch {
    /* ignore */
  }
  return { startedAt: null, accumulated: 0 };
}
export function saveTimer(t: TimerState) {
  try {
    localStorage.setItem(TKEY, JSON.stringify(t));
  } catch {
    /* ignore */
  }
}
export function elapsedMs(t: TimerState, now = Date.now()) {
  return t.accumulated + (t.startedAt ? now - t.startedAt : 0);
}
export function fmtClock(ms: number) {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
