#!/usr/bin/env node
/* Functional tests for MetaClean pure cleaners, extracted from ../index.html.
   DOM is stubbed; only binary logic (scan + lossless cleaners) is exercised. */
"use strict";
const fs = require("fs");
const path = require("path");

const htmlPath = path.join(__dirname, "..", "index.html");
const html = fs.readFileSync(htmlPath, "utf8");
const m = html.match(/<script[^>]*>([\s\S]*?)<\/script>/i);
if (!m) { console.error("FAIL: no script block"); process.exit(1); }
let script = m[1];
// Export pure functions before the IIFE closes
script = script.replace(/\}\)\(\);\s*$/,
  "globalThis.__api = { cleanIsoBmffLossless, cleanJpegLossless, cleanPngLossless, cleanWebpLossless, scanMetadata, detectFormat };\n})();");

// ---- DOM stubs ----
function fakeEl() {
  return {
    style: {}, dataset: {}, value: "", textContent: "", innerHTML: "", className: "",
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {}, appendChild() {}, click() {},
    querySelector: () => fakeEl(), querySelectorAll: () => [],
    getContext: () => ({}),
  };
}
global.document = {
  querySelector: () => fakeEl(),
  querySelectorAll: () => [],
  createElement: () => fakeEl(),
  addEventListener() {},
  body: fakeEl(),
};
global.window = global;

eval(script);
const api = global.__api;
if (!api) { console.error("FAIL: api not exported"); process.exit(1); }

let failures = 0;
function check(name, cond, extra = "") {
  console.log(`${cond ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`);
  if (!cond) failures++;
}
const contains = (u8, s) => Buffer.from(u8).toString("latin1").toLowerCase().includes(s.toLowerCase());

// ---------- 1. Video: real Flow file with C2PA ----------
const rawPath = path.join(process.env.HOME, "workspace/youtube-animasi-anak/output/mochi-42-raw.mp4");
const raw = new Uint8Array(fs.readFileSync(rawPath));
check("video raw has uuid/C2PA", contains(raw, "c2pa") && contains(raw, "jumb"));
const scanBefore = api.scanMetadata(raw, { format: "mp4" });
check("video scan detects AI label", scanBefore.hasAiLabel, JSON.stringify(scanBefore.aiFindings));
const v = api.cleanIsoBmffLossless(raw);
const vOut = Buffer.from(v.buffer);
fs.writeFileSync(path.join(__dirname, "mochi-42-cleaned.mp4"), vOut);
check("video cleaned: no c2pa string", !contains(vOut, "c2pa"));
check("video cleaned: no jumb string", !contains(vOut, "jumb"));
check("video cleaned: removed list mentions uuid", v.removed.some(r => r.includes("uuid")), v.removed.join(", "));
check("video cleaned size = raw - 6236 (uuid box)", vOut.length === raw.length - 6236,
  `${raw.length} -> ${vOut.length}`);
const scanAfter = api.scanMetadata(new Uint8Array(vOut), { format: "mp4" });
check("video rescan: no AI label", !scanAfter.hasAiLabel, JSON.stringify(scanAfter.aiFindings));

// ---------- 2. Photos: synthetic planted metadata ----------
const cases = [
  { file: "test-photo.jpg", format: "jpeg", clean: api.cleanJpegLossless,
    gone: ["TestCam", "AI-Generator", "trainedAlgorithmicMedia", "c2pa-test-manifest", "seed 42"] },
  { file: "test-photo.png", format: "png", clean: api.cleanPngLossless,
    gone: ["parameters", "Seed: 42", "trainedAlgorithmicMedia", "c2pa-manifest"] },
  { file: "test-photo.webp", format: "webp", clean: api.cleanWebpLossless,
    gone: ["TestCam", "trainedAlgorithmicMedia"] },
];
for (const c of cases) {
  const data = new Uint8Array(fs.readFileSync(path.join(__dirname, c.file)));
  const before = api.scanMetadata(data, { format: c.format });
  check(`${c.file} scan finds metadata`, before.entries.length > 0,
    `${before.entries.length} entries, ai=${before.hasAiLabel}`);
  check(`${c.file} scan detects AI label`, before.hasAiLabel, JSON.stringify(before.aiFindings));
  const res = c.clean(data);
  const outName = c.file.replace(/(\.\w+)$/, "_cleaned$1");
  fs.writeFileSync(path.join(__dirname, outName), Buffer.from(res.buffer));
  for (const s of c.gone) check(`${c.file} cleaned: "${s}" gone`, !contains(res.buffer, s));
  const after = api.scanMetadata(res.buffer, { format: c.format });
  check(`${c.file} rescan: no AI label`, !after.hasAiLabel, JSON.stringify(after.aiFindings));
  check(`${c.file} removed list non-empty`, res.removed.length > 0, res.removed.join(", "));
  console.log(`      ${c.file}: ${data.length} -> ${res.buffer.length} bytes`);
}

console.log(failures === 0 ? "\nALL TESTS PASS" : `\n${failures} FAILURES`);
process.exit(failures === 0 ? 0 : 1);
