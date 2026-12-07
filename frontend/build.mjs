// Production bundle with esbuild: node build.mjs  ->  dist/
// API_URL sets the default API address shown at sign-in. Never put a key here.
import { copyFile, mkdir, rm } from "node:fs/promises";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
// Resolve from node_modules, or from ESBUILD_PATH where packages are preinstalled elsewhere.
const { build } = require(process.env.ESBUILD_PATH || "esbuild");

await rm("dist", { recursive: true, force: true });
await mkdir("dist");
await build({
  entryPoints: ["src/main.tsx"], outfile: "dist/app.js", bundle: true, minify: true, format: "iife", target: "es2022",
  jsx: "automatic", legalComments: "eof", logLevel: "info",
  nodePaths: process.env.NODE_PATH ? process.env.NODE_PATH.split(":") : [],
  define: { "process.env.NODE_ENV": '"production"', __API_URL__: JSON.stringify(process.env.API_URL || "http://localhost:8000") },
});
await copyFile("index.html", "dist/index.html");
await copyFile("src/styles.css", "dist/app.css");
