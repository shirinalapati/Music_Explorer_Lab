import { describe, expect, it } from "vitest";
import { deckKey, fmtClock, isTypingTarget } from "../../src/deck/channel";

const el = (tagName: string, extra: Record<string, unknown> = {}) =>
  ({ tagName, isContentEditable: false, getAttribute: () => null, ...extra }) as unknown as EventTarget;
const key = (k: string, target: EventTarget | null = el("DIV"), mods: Partial<KeyboardEvent> = {}) =>
  deckKey({ key: k, metaKey: false, ctrlKey: false, altKey: false, defaultPrevented: false, target, ...mods } as KeyboardEvent);

describe("presentation keys", () => {
  it("maps navigation keys", () => {
    expect(key("ArrowRight")).toBe("next");
    expect(key("PageDown")).toBe("next");
    expect(key(" ")).toBe("next");
    expect(key("ArrowLeft")).toBe("prev");
    expect(key("Home")).toBe("first");
    expect(key("End")).toBe("last");
    expect(key("Escape")).toBe("overview");
    expect(key("f")).toBe("fullscreen");
    expect(key("P")).toBe("presenter");
    expect(key("x")).toBeNull();
  });
  it("never intercepts keys while typing a song", () => {
    const input = el("INPUT", { type: "search" });
    for (const k of ["ArrowRight", "ArrowLeft", " ", "f", "p", "Home", "End", "Escape"]) expect(key(k, input)).toBeNull();
    expect(key("f", el("TEXTAREA"))).toBeNull();
    expect(key("p", el("DIV", { isContentEditable: true }))).toBeNull();
    expect(isTypingTarget(el("INPUT", { type: "text" }))).toBe(true);
  });
  it("leaves range sliders and checkboxes navigable, but not Space on buttons", () => {
    expect(isTypingTarget(el("INPUT", { type: "range" }))).toBe(false);
    expect(key(" ", el("BUTTON"))).toBeNull();
    expect(key("ArrowRight", el("BUTTON"))).toBe("next");
  });
  it("ignores modified keys (browser shortcuts)", () => {
    expect(key("f", el("DIV"), { metaKey: true })).toBeNull();
    expect(key("p", el("DIV"), { ctrlKey: true })).toBeNull();
  });
  it("formats the presenter clock", () => {
    expect(fmtClock(0)).toBe("0:00");
    expect(fmtClock(65_000)).toBe("1:05");
    expect(fmtClock(420_000)).toBe("7:00");
  });
});
