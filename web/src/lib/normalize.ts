// Mirrors pipeline/common.py::norm_text so query keys match the keys the index was built with.
// Accent/case folding, '&' -> 'and', apostrophes dropped, other punctuation -> space,
// optional removal of featured-artist credits. '&', ',' and 'x' are not split.

const FEAT_PAREN = /\s*[([]\s*(feat\.?|ft\.?|featuring|with)\s[^)\]]*[)\]]/giu;
const FEAT_TAIL = /\s+(feat\.?|ft\.?|featuring)\s.*$/iu;
const PUNCT = /[^\p{L}\p{N}_\s]+/gu;
const WS = /\s+/gu;
const MARKS = /\p{Mn}/gu;

export function normText(s: string | null | undefined, dropFeat = false): string {
  if (!s) return "";
  let t = s;
  if (dropFeat) {
    t = t.replace(FEAT_PAREN, " ");
    t = t.replace(FEAT_TAIL, "");
  }
  t = t.normalize("NFKD").replace(MARKS, "").toLowerCase();
  t = t.replace(/&/g, " and ").replace(/[’'`]/g, "");
  t = t.replace(PUNCT, " ");
  return t.replace(WS, " ").trim();
}

export function tokens(s: string): string[] {
  return s ? s.split(" ").filter(Boolean) : [];
}
