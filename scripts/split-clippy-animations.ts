#!/usr/bin/env bun
import fs from "node:fs";
import { $ } from "bun";
import sharp from "sharp";

const root = `${import.meta.dir}/..`;
const acsFile = `${root}/third-party/clippitMS/CLIPPIT.ACS`;
const acsImageDir = `${root}/.out/acs-images`;
const outDir = `${root}/assets/animations`;
const webpDir = `${outDir}/webp`;
const stripDir = `${outDir}/strips`;
const sheetDir = `${outDir}/sheets`;
const previewDir = `${root}/.out/animations`;

const CELL_W = 124;
const CELL_H = 93;
const COLS = 22;
const ROWS = 41;
const SHEET_COLS = 8;
const TRANSPARENT = { r: 255, g: 0, b: 255, alpha: 0 };

type Frame = { imageIndex: number; durationCs: number };
type Animation = { name: string; transition: number; returnAnimation: string; frames: Frame[] };

class Reader {
  constructor(public data: Buffer) {}
  u8(o: number) { return this.data.readUInt8(o); }
  u16(o: number) { return this.data.readUInt16LE(o); }
  s16(o: number) { return this.data.readInt16LE(o); }
  u32(o: number) { return this.data.readUInt32LE(o); }
  string(offset: number): [string, number] {
    const length = this.u32(offset);
    offset += 4;
    if (length === 0) return ["", offset];
    const value = this.data.subarray(offset, offset + length * 2).toString("utf16le");
    return [value, offset + (length + 1) * 2];
  }
}

function parseAcs(path: string): Animation[] {
  if (!fs.existsSync(path)) {
    throw new Error(`Missing ${path}. Expected committed third-party asset at third-party/clippitMS/CLIPPIT.ACS.`);
  }
  const reader = new Reader(fs.readFileSync(path));
  if (reader.u32(0) !== 0xabcdabc3) throw new Error(`${path} is not an ACS v2 file`);

  const animationListOffset = reader.u32(12);
  const animationCount = reader.u32(animationListOffset);
  let off = animationListOffset + 4;
  const locators: Array<{ name: string; infoOffset: number; infoSize: number }> = [];
  for (let i = 0; i < animationCount; i++) {
    const [name, off1] = reader.string(off);
    off = off1;
    const infoOffset = reader.u32(off);
    const infoSize = reader.u32(off + 4);
    off += 8;
    locators.push({ name, infoOffset, infoSize });
  }

  const animations: Animation[] = [];
  for (const { name, infoOffset, infoSize } of locators) {
    const end = infoOffset + infoSize;
    let p = infoOffset;
    let upper: string;
    [upper, p] = reader.string(p);
    const transition = reader.u8(p); p += 1;
    let returnAnimation: string;
    [returnAnimation, p] = reader.string(p);
    const frameCount = reader.u16(p); p += 2;

    const frames: Frame[] = [];
    for (let f = 0; f < frameCount; f++) {
      const imageCount = reader.u16(p); p += 2;
      const frameImages: number[] = [];
      for (let i = 0; i < imageCount; i++) {
        const imageIndex = reader.u32(p);
        const xOff = reader.s16(p + 4);
        const yOff = reader.s16(p + 6);
        p += 8;
        if (xOff !== 0 || yOff !== 0) throw new Error(`${name} uses image offsets that this sheet-based renderer cannot compose`);
        frameImages.push(imageIndex);
      }
      if (frameImages.length > 1) throw new Error(`${name} has a frame with ${frameImages.length} images`);
      p += 2;
      const durationCs = reader.u16(p); p += 2;
      p += 2;
      const branchCount = reader.u8(p); p += 1 + branchCount * 4;
      const overlayCount = reader.u8(p); p += 1;
      for (let o = 0; o < overlayCount; o++) {
        const hasRegion = reader.u8(p + 5);
        p += 14;
        if (hasRegion) {
          const regionSize = reader.u32(p);
          p += 4 + regionSize;
        }
      }
      frames.push({ imageIndex: frameImages[0] ?? -1, durationCs });
    }
    if (p !== end) throw new Error(`${name} parse ended at ${p}; expected ${end}`);
    animations.push({ name: upper || name, transition, returnAnimation, frames });
  }
  return animations;
}

function checkerboard(width: number, height: number, block = 16): Buffer {
  const buf = Buffer.alloc(width * height * 4);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const dark = (Math.floor(x / block) + Math.floor(y / block)) % 2 === 0;
      const v = dark ? 230 : 255;
      const i = (y * width + x) * 4;
      buf[i] = v; buf[i + 1] = v; buf[i + 2] = v; buf[i + 3] = 255;
    }
  }
  return buf;
}

function escapeXml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[c]!));
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]!));
}

function filenameStem(start: number, end: number, name: string): string {
  const slug = name.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return `${String(start).padStart(3, "0")}-${String(end).padStart(3, "0")}-${slug}`;
}

function durationSummary(durationsMs: number[]): string {
  const runs: string[] = [];
  let start = 0;
  for (let i = 1; i <= durationsMs.length; i++) {
    if (i === durationsMs.length || durationsMs[i] !== durationsMs[start]) {
      const length = i - start;
      const suffix = length > 1 ? `x${length}` : "";
      runs.push(`${durationsMs[start]}${suffix}`);
      start = i;
    }
  }
  return runs.join(", ");
}

async function loadCellBuffer(imageIndex: number): Promise<Buffer> {
  if (imageIndex < 0) {
    return await sharp({
      create: { width: CELL_W, height: CELL_H, channels: 4, background: TRANSPARENT },
    }).png().toBuffer();
  }
  const padded = String(imageIndex).padStart(3, "0");
  const src = `${acsImageDir}/${padded}.png`;
  return await sharp({
    create: { width: CELL_W, height: CELL_H, channels: 4, background: TRANSPARENT },
  })
    .composite([{ input: src, top: 0, left: 0 }])
    .png()
    .toBuffer();
}

await $`bun ${root}/scripts/extract-acs-images.ts`.cwd(root);

const animations = parseAcs(acsFile);
const imageMetadata = JSON.parse(fs.readFileSync(`${acsImageDir}/images.json`, "utf-8")).images;

fs.rmSync(webpDir, { recursive: true, force: true });
fs.rmSync(stripDir, { recursive: true, force: true });
fs.rmSync(sheetDir, { recursive: true, force: true });
fs.rmSync(`${outDir}/apng`, { recursive: true, force: true });
fs.mkdirSync(webpDir, { recursive: true });
fs.mkdirSync(stripDir, { recursive: true });
fs.mkdirSync(sheetDir, { recursive: true });
fs.mkdirSync(previewDir, { recursive: true });

type Record = {
  name: string; stem: string;
  start_frame: number; end_frame: number;
  frame_count: number; duration_ms: number; duration_summary: string;
  transition: number; return_animation: string;
  webp_file: string; strip_file: string; sheet_file: string;
  image_indices: number[]; durations_ms: number[];
  frames: Array<{ frame: number; image_index: number; duration_cs: number; duration_ms: number; image: unknown }>;
  raw_json: string;
};

const records: Record[] = [];
let globalFrame = 1;
for (const animation of animations) {
  const start = globalFrame;
  const end = start + animation.frames.length - 1;
  const stem = filenameStem(start, end, animation.name);
  const cells = await Promise.all(animation.frames.map((f) => loadCellBuffer(f.imageIndex)));
  const durationsMs = animation.frames.map((f) => Math.max(10, f.durationCs * 10));

  const webpPath = `${webpDir}/${stem}.webp`;
  const stripPath = `${stripDir}/${stem}-strip.png`;
  const sheetPath = `${sheetDir}/${stem}-sheet.png`;

  if (cells.length === 1) {
    await sharp(cells[0]).webp({ lossless: true }).toFile(webpPath);
  } else {
    await sharp(cells, { join: { animated: true } })
      .webp({ delay: durationsMs, loop: 0, lossless: true })
      .toFile(webpPath);
  }

  await sharp({
    create: { width: cells.length * CELL_W, height: CELL_H, channels: 4, background: TRANSPARENT },
  })
    .composite(cells.map((input, i) => ({ input, top: 0, left: i * CELL_W })))
    .png()
    .toFile(stripPath);

  const sheetRows = Math.ceil(cells.length / SHEET_COLS);
  const sheetW = SHEET_COLS * CELL_W;
  const sheetH = sheetRows * CELL_H;
  const labels = cells.map((_, i) => {
    const col = i % SHEET_COLS;
    const row = Math.floor(i / SHEET_COLS);
    return `<text x="${col * CELL_W + 2}" y="${row * CELL_H + 12}" font-family="monospace" font-size="11" fill="black">${i + 1}</text>`;
  });
  const labelsSvg = `<svg width="${sheetW}" height="${sheetH}" xmlns="http://www.w3.org/2000/svg">${labels.join("")}</svg>`;
  const checker = await sharp(checkerboard(sheetW, sheetH), {
    raw: { width: sheetW, height: sheetH, channels: 4 },
  }).png().toBuffer();
  await sharp(checker)
    .composite([
      ...cells.map((input, i) => ({
        input,
        top: Math.floor(i / SHEET_COLS) * CELL_H,
        left: (i % SHEET_COLS) * CELL_W,
      })),
      { input: Buffer.from(labelsSvg), top: 0, left: 0 },
    ])
    .png()
    .toFile(sheetPath);

  const frameRecords = animation.frames.map((f, idx) => ({
    frame: idx + 1,
    image_index: f.imageIndex,
    duration_cs: f.durationCs,
    duration_ms: Math.max(10, f.durationCs * 10),
    image: f.imageIndex >= 0 ? imageMetadata[f.imageIndex] : null,
  }));
  const record: Record = {
    name: animation.name,
    stem,
    start_frame: start,
    end_frame: end,
    frame_count: cells.length,
    duration_ms: durationsMs.reduce((a, b) => a + b, 0),
    duration_summary: durationSummary(durationsMs),
    transition: animation.transition,
    return_animation: animation.returnAnimation,
    webp_file: `${stem}.webp`,
    strip_file: `${stem}-strip.png`,
    sheet_file: `${stem}-sheet.png`,
    image_indices: animation.frames.map((f) => f.imageIndex),
    durations_ms: durationsMs,
    frames: frameRecords,
    raw_json: JSON.stringify({
      name: animation.name,
      transition: animation.transition,
      return_animation: animation.returnAnimation,
      frames: frameRecords,
    }, null, 2),
  };
  records.push(record);
  globalFrame = end + 1;
  console.log(`  ${stem}  ${cells.length} frames`);
}

const manifest = {
  source_acs: "third-party/clippitMS/CLIPPIT.ACS",
  background: "#ff00ff",
  grid: { columns: COLS, rows: ROWS, cell_width: CELL_W, cell_height: CELL_H },
  timing_source: "Microsoft Agent ACS frame durations, in centiseconds",
  review_sheet_columns: SHEET_COLS,
  animations: records,
};

await Bun.write(`${outDir}/manifest.json`, JSON.stringify(manifest, null, 2) + "\n");

const nav = records
  .map((r) => `      <a href="#${r.stem}">${String(r.start_frame).padStart(3, "0")}-${String(r.end_frame).padStart(3, "0")}</a>`)
  .join("\n");
const clips = records
  .map((r) =>
    `      <article class="clip" id="${r.stem}">` +
    `<header><a href="#${r.stem}">${String(r.start_frame).padStart(3, "0")}-${String(r.end_frame).padStart(3, "0")}</a>` +
    `<strong>${escapeHtml(r.name)}</strong><span>${r.frame_count} frames, ${r.duration_ms} ms</span></header>` +
    `<div class="durations">durations: ${escapeHtml(r.duration_summary)}</div>` +
    `<details><summary>raw ACS JSON</summary><pre>${escapeHtml(r.raw_json)}</pre></details>` +
    `<div class="media"><div class="playback"><img src="../../assets/animations/webp/${r.webp_file}" alt="${escapeHtml(r.name)}">` +
    `<a href="../../assets/animations/webp/${r.webp_file}">webp</a>` +
    `<a href="../../assets/animations/strips/${r.strip_file}">strip</a>` +
    `<a href="../../assets/animations/sheets/${r.sheet_file}">sheet</a></div>` +
    `<img class="sheet" src="../../assets/animations/sheets/${r.sheet_file}" alt="${escapeHtml(r.name)} frames"></div>` +
    `</article>`,
  )
  .join("\n");

const html = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Clippy ACS Animations</title>
    <style>
      :root { color-scheme: light; --border: #d7d7d7; --panel: #fff; --muted: #666; }
      body { margin: 0; background: #f5f5f5; color: #222; font-family: system-ui, sans-serif; }
      .top { position: sticky; top: 0; z-index: 1; padding: 14px 20px 12px; background: rgba(245, 245, 245, 0.96); border-bottom: 1px solid var(--border); }
      h1 { margin: 0 0 10px; font-size: 20px; font-weight: 650; }
      nav { display: flex; flex-wrap: wrap; gap: 6px; }
      nav a, .playback a { color: #1f4d7a; text-decoration: none; }
      nav a { padding: 2px 6px; background: var(--panel); border: 1px solid var(--border); border-radius: 4px; font-size: 12px; }
      .clips { display: flex; flex-direction: column; gap: 14px; padding: 20px; }
      .clip { margin: 0; padding: 12px; background: var(--panel); border: 1px solid var(--border); border-radius: 6px; }
      header { display: flex; align-items: baseline; gap: 10px; margin-bottom: 6px; }
      header a { color: #1f4d7a; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 13px; text-decoration: none; }
      header strong { font-size: 15px; }
      header span, .durations { color: var(--muted); font-size: 13px; }
      .durations { margin-bottom: 10px; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
      details { margin: 0 0 10px; }
      summary { cursor: pointer; color: #1f4d7a; font-size: 13px; }
      pre { max-height: 260px; overflow: auto; padding: 10px; background: #f7f7f7; border: 1px solid var(--border); border-radius: 4px; font-size: 12px; }
      .media { display: flex; align-items: flex-start; gap: 14px; }
      .playback { width: 124px; flex: 0 0 auto; }
      .playback img { display: block; width: 124px; height: 93px; margin-bottom: 8px; background: linear-gradient(45deg, #ddd 25%, transparent 25%), linear-gradient(-45deg, #ddd 25%, transparent 25%), linear-gradient(45deg, transparent 75%, #ddd 75%), linear-gradient(-45deg, transparent 75%, #ddd 75%); background-color: #fff; background-position: 0 0, 0 8px, 8px -8px, -8px 0; background-size: 16px 16px; }
      .playback a { display: inline-block; margin-right: 8px; font-size: 12px; }
      .sheet { width: 992px; max-width: calc(100vw - 210px); height: auto; border: 1px solid var(--border); }
      @media (max-width: 760px) { .media { display: block; } .playback { width: auto; margin-bottom: 10px; } .sheet { max-width: 100%; } }
    </style>
  </head>
  <body>
    <section class="top">
      <h1>Clippy ACS Animations</h1>
      <nav>
${nav}
      </nav>
    </section>
    <main class="clips">
${clips}
    </main>
  </body>
</html>
`;
await Bun.write(`${previewDir}/index.html`, html);
await Bun.write(`${previewDir}/preview.html`, html);
