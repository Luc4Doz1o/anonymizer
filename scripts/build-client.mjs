import { build } from "esbuild";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, "..");
const outDir = path.join(rootDir, "public", "assets");

await mkdir(outDir, { recursive: true });

await build({
  entryPoints: [path.join(rootDir, "client", "main.jsx")],
  outfile: path.join(outDir, "app.js"),
  bundle: true,
  format: "esm",
  jsx: "automatic",
  platform: "browser",
  target: ["es2020"],
  sourcemap: true,
  loader: {
    ".css": "css"
  }
});

console.log("Frontend build completata in public/assets");
