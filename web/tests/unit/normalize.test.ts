import { describe, expect, it } from "vitest";
import cases from "../fixtures/normalize_cases.json";
import { normText, tokens } from "../../src/lib/normalize";

describe("normText mirrors pipeline/common.py::norm_text", () => {
  for (const c of cases as { input: string; dropFeat: boolean; expected: string }[]) {
    it(`${JSON.stringify(c.input)} dropFeat=${c.dropFeat}`, () => {
      expect(normText(c.input, c.dropFeat)).toBe(c.expected);
    });
  }
  it("keeps 'with' inside titles but drops '(with X)' credits", () => {
    expect(normText("Dancing With Myself", true)).toBe("dancing with myself");
    expect(normText("Sunflower (with Swae Lee)", true)).toBe("sunflower");
  });
  it("tokens splits on single spaces and ignores empties", () => {
    expect(tokens("one more time")).toEqual(["one", "more", "time"]);
    expect(tokens("")).toEqual([]);
  });
});
