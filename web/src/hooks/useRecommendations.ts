import { useEffect, useMemo, useState } from "react";
import { getManifest, getNeighbors, getRecords } from "../lib/data";
import { PairSim, recommend, type RankResult, type SeedInput } from "../lib/recommend";
import type { Manifest, RecordRow } from "../lib/types";
import { useAppState, useHidden } from "../lib/store";

export interface RecState {
  loading: boolean;
  error: string | null;
  manifest: Manifest | null;
  seeds: RecordRow[];
  unusable: RecordRow[];
  result: RankResult | null;
  recs: Map<number, RecordRow>;
  ps: PairSim | null;
}

export function useManifest() {
  const [m, setM] = useState<Manifest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    getManifest().then(setM, (e) => setErr(String(e.message ?? e)));
  }, []);
  return { manifest: m, error: err };
}

/** Loads seed records, their neighbor lists and candidate records; ranks synchronously. */
export function useRecommendations(): RecState {
  const app = useAppState();
  const hidden = useHidden();
  const [loaded, setLoaded] = useState<{ key: string; manifest: Manifest; seeds: SeedInput[]; seedRecs: RecordRow[]; recs: Map<number, RecordRow> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const key = app.submitted ? app.seeds.join(",") : "";

  useEffect(() => {
    if (!key) {
      setLoaded(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    (async () => {
      const manifest = await getManifest();
      const ids = key.split(",").map(Number);
      const seedMap = await getRecords(ids);
      const seedRecs = ids.map((i) => seedMap.get(i)).filter((r): r is RecordRow => !!r);
      const lists = await Promise.all(seedRecs.map((r) => (r.method ? getNeighbors(r.idx) : Promise.resolve({ method: 0, list: [] }))));
      const seeds: SeedInput[] = seedRecs.map((rec, i) => ({ rec, nbrs: lists[i].list, method: lists[i].method }));
      const allIdx = new Set<number>();
      seeds.forEach((s) => s.nbrs.forEach((n) => allIdx.add(n.idx)));
      const recs = await getRecords(allIdx);
      seedRecs.forEach((r) => recs.set(r.idx, r));
      if (!cancelled) setLoaded({ key, manifest, seeds, seedRecs, recs });
    })()
      .catch((e) => !cancelled && setError(`Could not load recommendations: ${e?.message ?? e}. Check your connection and try again.`))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [key]);

  const ps = useMemo(() => (loaded ? new PairSim(loaded.manifest) : null), [loaded]);
  const hiddenSet = useMemo(() => new Set(hidden.map((h) => h.idx)), [hidden]);

  const result = useMemo(() => {
    if (!loaded || !ps) return null;
    const usable = loaded.seeds.filter((s) => s.method > 0 && s.nbrs.length > 0);
    if (!usable.length) return null;
    return recommend(usable, loaded.recs, { differentArtists: app.differentArtists, variety: app.variety, hidden: hiddenSet, n: 10 }, loaded.manifest, ps);
  }, [loaded, ps, app.differentArtists, app.variety, hiddenSet]);

  const usableSeeds = loaded ? loaded.seeds.filter((s) => s.method > 0 && s.nbrs.length > 0).map((s) => s.rec) : [];
  const unusable = loaded ? loaded.seeds.filter((s) => !(s.method > 0 && s.nbrs.length > 0)).map((s) => s.rec) : [];
  return {
    loading,
    error,
    manifest: loaded?.manifest ?? null,
    seeds: usableSeeds,
    unusable,
    result,
    recs: loaded?.recs ?? new Map(),
    ps,
  };
}
