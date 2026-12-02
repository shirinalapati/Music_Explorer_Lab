// Shared types for the static data contract produced by pipeline/export_site.py.

export interface ZParams {
  transform: "none" | "log2" | "log1p" | "logit";
  center: number;
  spread: number;
  weight: number;
}

export interface FeatureMeta {
  key: string;
  label: string;
  unit: string; // human unit, e.g. "BPM"
  scale: number; // stored value = round(real * scale)
  decimals: number;
  description: string;
  p10: number;
  median: number;
  p90: number;
  z: ZParams | null; // null => not used in the acoustic model (shown for context only)
}

export interface ExampleSet {
  id: string;
  label: string;
  note: string;
  seeds: number[]; // catalog indices
}

export interface MethodInfo {
  code: number;
  key: string;
  label: string;
  short: string;
  description: string;
}

export interface Manifest {
  version: string;
  builtUtc: string;
  blockSize: number;
  nbrBlockSize: number;
  nRecords: number;
  features: FeatureMeta[];
  keyWeight: number;
  modeWeight: number;
  simTau: number;
  tags: string[];
  methods: MethodInfo[];
  examples: ExampleSet[];
  window: { start: string; end: string; label: string };
  counts: Record<string, number>;
  search: { files: number; cap: number };
  model: { name: string; K: number; multiSeedBonus: number; coFloor: number };
}

/** Evidence tiers (bit flags). */
export const TIER_AUDIO = 1;
export const TIER_COLISTEN = 2;
export const TIER_TAGS = 4;

export interface RecordRow {
  idx: number;
  mbid: string;
  title: string;
  artist: string; // display credit, e.g. "Marshmello feat. Khalid"
  artistKey: number; // primary artist id (for "different artists only")
  year: number | null;
  version: string | null; // e.g. "live", "remix", "radio edit"
  release: string | null;
  tier: number; // TIER_* flags
  listeners: number; // distinct ListenBrainz listeners in the window (provenance-filtered)
  sg: number; // song group id (same credited artist + same base title)
  method: number; // neighbor method code used for this record (0 = cannot seed)
  feats: (number | null)[]; // real-unit values aligned with manifest.features; null = unknown
  tags: number[]; // indices into manifest.tags
  url: string | null; // direct streaming/download page listed on MusicBrainz, if any
}

export interface Neighbor {
  idx: number;
  sim: number; // 0..1 closeness in the method's space (relative, not a probability)
  co: number; // shared listeners in the window (0 = not available / below privacy floor)
}

export interface NeighborList {
  method: number;
  list: Neighbor[];
}

export interface SearchHit {
  idx: number;
  title: string;
  artist: string;
  year: number | null;
  version: string | null;
  tier: number;
  listeners: number;
  score: number;
}

// ------------------------------------------------------------------ findings.json (analysis outputs)
export interface FigureSpec {
  id: string; // stable id, e.g. "funnel", "tempo", "dance_tempo", "genre", "models", "tradeoff"
  n: number; // figure number in the report
  title: string;
  question: string;
  insight: string;
  why: string; // why this chart form
  alt: string; // text alternative
  misleading: string; // one way the chart could be misread
  access?: string; // accessibility choices
  data: unknown[]; // Plotly traces (numbers computed by the pipeline)
  layout: Record<string, unknown>;
  table: { columns: string[]; rows: (string | number | null)[][] };
  file?: string; // static figure path in the repository (PNG/PDF)
}

export interface Kpi {
  id: string;
  label: string;
  value: string;
  note?: string;
}

export interface CleaningStep {
  step: string;
  before: number | null;
  after: number;
  note: string;
}

export interface ModelRow {
  model: string;
  label: string;
  recall: number;
  recallLo: number;
  recallHi: number;
  ndcg: number;
  ndcgLo: number;
  ndcgHi: number;
  artistDiversity: number;
  coverage: number;
  users: number;
}

export interface Findings {
  builtUtc: string;
  question: string;
  kpis: Kpi[];
  cleaning: CleaningStep[];
  figures: FigureSpec[];
  models: ModelRow[];
  defaultModel: string;
  evaluation: { split: string; users: number; seedsPerUser: number; k: number; bootstrap: number; notes: string[]; bySupport: { level: string; users: number; recall: number; lo: number; hi: number; baseline?: number | null }[] };
  test: { name: string; hypothesis: string; statistic: string; effect: string; ci: string; p: string; n: string; conclusion: string } | null;
  probes: { query: string; found: string; usable: boolean; tier: string; duplicates: number; note: string }[];
  limits: string[];
  /** Exploratory Kruskal–Wallis test of tempo across the 10 most common genre tags (epsilon2 = effect size). */
  genreTest?: { H: number; p: number; epsilon2: number; groups: number; n: number } | null;
  performance?: Performance | null;
  demoSnapshot?: DemoSnapshot | null;
}

export interface PerfRun {
  label: string;
  measuredUtc: string;
  environment: string;
  server: string;
  queries: number;
  searchMedianMs: number;
  searchMaxMs: number;
  sets: number;
  recColdMedianMs: number;
  recColdMaxMs: number;
  recWarmMedianMs: number;
}

export interface Performance {
  bundle: { bytes: number; files: number; records: number } | null;
  runs: PerfRun[];
}

export interface SnapshotRow {
  title: string;
  artist: string;
  year: number | null;
  version: string;
  matched: string;
  closeness: number;
  evidence: string;
}

export interface DemoSnapshot {
  set: string;
  seeds: { title: string; artist: string; year: number | null; tier: string }[];
  closest: SnapshotRow[];
  variety: number;
  varied: SnapshotRow[];
  entered: number;
  artistsClosest: number;
  artistsVaried: number;
}
