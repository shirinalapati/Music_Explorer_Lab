import { describe, expect, it } from "vitest";
import { rankHits } from "../../src/lib/data";
import { normText, tokens } from "../../src/lib/normalize";

type Raw = [number, string, string, number | null, string | null, number, number, number];
const prep = (rows: Raw[]) =>
  rows.map((raw) => {
    const t = normText(raw[1], true), a = normText(raw[2], true);
    return { raw, key: raw[7] === 0 ? `${t} ${a}` : `${a} ${t}`, toks: tokens(`${t} ${a}`) };
  });

const rows: Raw[] = [
  [1, "One More Time", "Daft Punk", 2000, null, 3, 120, 0],
  [1, "One More Time", "Daft Punk", 2000, null, 3, 120, 1],
  [2, "One More Time", "Some Cover Band", 2015, null, 1, 0, 0],
  [3, "One More Light", "Linkin Park", 2017, null, 3, 40, 0],
  [4, "Alone", "Marshmello", 2016, null, 3, 90, 0],
  [5, "Alone", "Heart", 1987, null, 1, 10, 0],
];

describe("search ranking", () => {
  it("prefers prefix matches and more-listened songs, one row per song", () => {
    const hits = rankHits(prep(rows), normText("one more time", true), 10);
    expect(hits.map((h) => h.idx)).toEqual([1, 2]);
  });
  it("matches artist + title in any order by token prefixes", () => {
    const hits = rankHits(prep(rows), normText("daft one more", true), 10);
    expect(hits[0].idx).toBe(1);
  });
  it("keeps same-titled songs by different artists as separate results", () => {
    const hits = rankHits(prep(rows), normText("alone", true), 10);
    expect(hits.map((h) => h.artist)).toEqual(["Marshmello", "Heart"]);
  });
  it("is accent and punctuation insensitive", () => {
    const hits = rankHits(prep([[9, "Hoppípolla", "Sigur Rós", 2005, null, 3, 5, 0]]), normText("hoppipolla", true), 5);
    expect(hits).toHaveLength(1);
  });
});
