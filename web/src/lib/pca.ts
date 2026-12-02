// 2-D PCA for the local similarity map (only the songs on screen are projected).

export interface Projection {
  xy: [number, number][];
  explained: number; // share of total variance captured by the two axes
}

function jacobiEigen(a: number[][]): { values: number[]; vectors: number[][] } {
  const n = a.length;
  const A = a.map((r) => r.slice());
  const V: number[][] = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => (i === j ? 1 : 0)));
  for (let sweep = 0; sweep < 60; sweep++) {
    let off = 0;
    for (let p = 0; p < n; p++) for (let q = p + 1; q < n; q++) off += A[p][q] * A[p][q];
    if (off < 1e-12) break;
    for (let p = 0; p < n; p++)
      for (let q = p + 1; q < n; q++) {
        if (Math.abs(A[p][q]) < 1e-14) continue;
        const theta = (A[q][q] - A[p][p]) / (2 * A[p][q]);
        const t = Math.sign(theta || 1) / (Math.abs(theta) + Math.sqrt(theta * theta + 1));
        const c = 1 / Math.sqrt(t * t + 1), s = t * c;
        for (let k = 0; k < n; k++) {
          const akp = A[k][p], akq = A[k][q];
          A[k][p] = c * akp - s * akq;
          A[k][q] = s * akp + c * akq;
        }
        for (let k = 0; k < n; k++) {
          const apk = A[p][k], aqk = A[q][k];
          A[p][k] = c * apk - s * aqk;
          A[q][k] = s * apk + c * aqk;
        }
        for (let k = 0; k < n; k++) {
          const vkp = V[k][p], vkq = V[k][q];
          V[k][p] = c * vkp - s * vkq;
          V[k][q] = s * vkp + c * vkq;
        }
      }
  }
  return { values: A.map((r, i) => r[i]), vectors: V };
}

export function pca2(rows: Float64Array[]): Projection {
  const n = rows.length;
  if (n === 0) return { xy: [], explained: 0 };
  const d = rows[0].length;
  const mean = new Array(d).fill(0), cnt = new Array(d).fill(0);
  for (const r of rows) for (let j = 0; j < d; j++) if (!Number.isNaN(r[j])) { mean[j] += r[j]; cnt[j]++; }
  for (let j = 0; j < d; j++) mean[j] = cnt[j] ? mean[j] / cnt[j] : 0;
  const X = rows.map((r) => Array.from(r, (v, j) => (Number.isNaN(v) ? 0 : v - mean[j])));
  const C = Array.from({ length: d }, () => new Array(d).fill(0));
  for (const x of X) for (let i = 0; i < d; i++) for (let j = i; j < d; j++) C[i][j] += x[i] * x[j];
  for (let i = 0; i < d; i++) for (let j = i; j < d; j++) { C[i][j] /= Math.max(1, n - 1); C[j][i] = C[i][j]; }
  const { values, vectors } = jacobiEigen(C);
  const order = values.map((v, i) => [v, i]).sort((a, b) => b[0] - a[0]).map((x) => x[1]);
  const total = values.reduce((s, v) => s + Math.max(0, v), 0) || 1;
  const e1 = order[0], e2 = order[1] ?? order[0];
  const xy = X.map((x) => {
    let a = 0, b = 0;
    for (let j = 0; j < d; j++) { a += x[j] * vectors[j][e1]; b += x[j] * vectors[j][e2]; }
    return [a, b] as [number, number];
  });
  return { xy, explained: (Math.max(0, values[e1]) + Math.max(0, values[e2] ?? 0)) / total };
}
