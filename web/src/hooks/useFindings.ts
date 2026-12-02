import { useEffect, useState } from "react";
import { getFindings } from "../lib/data";
import type { Findings } from "../lib/types";

export function useFindings() {
  const [f, setF] = useState<Findings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    setErr(null);
    getFindings().then(
      (v) => alive && setF(v),
      (e) => alive && setErr(String(e?.message ?? e)),
    );
    return () => {
      alive = false;
    };
  }, [attempt]);
  return { findings: f, error: err, retry: () => setAttempt((a) => a + 1) };
}
