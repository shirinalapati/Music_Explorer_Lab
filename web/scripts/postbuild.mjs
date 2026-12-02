// After `vite build`: write dist/build.json (which commit and data build this is) and point dist/data at
// the static data bundle (data/served/data) with a symlink instead of copying hundreds of megabytes.
import { existsSync, lstatSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { relative, resolve } from "node:path";

const dist = resolve("dist");
const target = resolve("..", "data", "served", "data");
const manifest = resolve(target, "v1", "manifest.json");
const link = resolve(dist, "data");
const data = existsSync(manifest) ? JSON.parse(readFileSync(manifest, "utf8")) : null;

writeFileSync(resolve(dist, "build.json"), JSON.stringify({
  commit: process.env.GIT_SHA || "local",
  builtUtc: new Date().toISOString(),
  dataBuiltUtc: data?.builtUtc ?? null,
  records: data?.nRecords ?? null,
}, null, 1));

if (!data) {
  console.warn("postbuild: no data bundle at data/served/data/v1. Run `bash scripts/quickstart.sh` (downloads the published bundle) or `bash pipeline/run_all.sh` (rebuilds it).");
  process.exit(0);
}
try {
  lstatSync(link);
  rmSync(link, { recursive: true, force: true });
} catch {
  /* no previous link */
}
symlinkSync(relative(dist, target), link, "dir");
console.log(`postbuild: dist/data -> ${relative(dist, target)} (${data.nRecords} records)`);
