import { existsSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const root = new URL(".", import.meta.url);
const read = (path) => readFileSync(new URL(path, root), "utf8");
const lock = JSON.parse(read("package-lock.json")).packages;
const reviewed = new Set(["MIT", "MIT OR Apache-2.0", "BSD-3-Clause", "ISC", "OFL-1.1", "Apache-2.0"]);
const bundled = [
  "react",
  "react-dom",
  "scheduler",
  "lucide-react",
  "@fontsource-variable/inter",
  "@fontsource/ibm-plex-mono",
  "vite",
];
export function notices() {
  return `${bundled
    .map((name) => {
      const path = `node_modules/${name}`;
      const text =
        name === "vite"
          ? read(`${path}/LICENSE.md`).split("# Licenses of bundled dependencies")[0]
          : read(`${path}/LICENSE`);
      return [`${name} ${lock[path].version}`, text.trim()].join("\n\n");
    })
    .join("\n\n==========\n\n")}\n`;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const totals = {};
  let installed = 0;
  for (const [path, entry] of Object.entries(lock)) {
    if (path === "") continue;
    if (!reviewed.has(entry.license)) throw Error(`Review license for ${path}`);
    if (
      !entry.dev &&
      !bundled.includes(path.slice("node_modules/".length)) &&
      !["node_modules/@types/react", "node_modules/csstype"].includes(path)
    )
      throw Error(`Review runtime dependency ${path}`);
    totals[entry.license] = (totals[entry.license] ?? 0) + 1;
    if (existsSync(new URL(`${path}/package.json`, root))) {
      const pkg = JSON.parse(read(`${path}/package.json`));
      if (pkg.license !== entry.license || pkg.version !== entry.version)
        throw Error(`Installed metadata mismatch for ${path}`);
      installed++;
    } else if (!entry.optional) throw Error(`Missing package ${path}`);
  }
  console.log({ totals, installed, noticeBytes: Buffer.byteLength(notices()) });
}
