#!/usr/bin/env bun
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import sharp from "sharp";

const root = `${import.meta.dir}/..`;
const animationsManifest = `${root}/assets/animations/manifest.json`;
const acsImageDir = `${root}/.out/acs-images`;
const assetsPet = `${root}/assets/pet`;
const reviewDir = `${root}/.out/pet`;
const petDir = path.resolve(
  (process.env.CODEX_HOME ?? path.join(os.homedir(), ".codex")),
  "pets/clippy",
);

const CELL_W = 192;
const CELL_H = 208;
const COLUMNS = 8;
const ROWS = 9;
const ATLAS_W = CELL_W * COLUMNS;
const ATLAS_H = CELL_H * ROWS;

type RowSpec = [state: string, row: number, frameCount: number, animationName: string];
const ROW_SPECS: RowSpec[] = [
  ["idle", 0, 6, "IDLE1_1"],
  ["running-right", 1, 8, "GESTURERIGHT"],
  ["running-left", 2, 8, "GESTURELEFT"],
  ["waving", 3, 4, "WAVE"],
  ["jumping", 4, 5, "GETATTENTION"],
  ["failed", 5, 8, "ALERT"],
  ["waiting", 6, 6, "IDLESIDETOSIDE"],
  ["running", 7, 6, "PROCESSING"],
  ["review", 8, 6, "CHECKINGSOMETHING"],
];

type Animation = {
  name: string;
  frame_count: number;
  frames: Array<{ image_index: number }>;
};

if (!fs.existsSync(animationsManifest)) {
  throw new Error("Run scripts/split-clippy-animations.ts before building the pet.");
}

const manifest = JSON.parse(fs.readFileSync(animationsManifest, "utf-8")) as { animations: Animation[] };
const animationsByName = new Map(manifest.animations.map((a) => [a.name, a]));

function sampleIndices(length: number, count: number): number[] {
  if (length < 1) throw new Error("cannot sample an empty animation");
  if (count === 1) return [0];
  if (length >= count) return Array.from({ length: count }, (_, i) => Math.round((i * (length - 1)) / (count - 1)));
  return Array.from({ length: count }, (_, i) => Math.min(i, length - 1));
}

async function fitToCell(srcPath: string): Promise<Buffer> {
  const trimmed = await sharp(srcPath).trim().toBuffer({ resolveWithObject: true });
  const meta = trimmed.info;
  const maxW = 172;
  const maxH = 160;
  const scale = Math.min(maxW / meta.width, maxH / meta.height, 1.45);
  const w = Math.max(1, Math.round(meta.width * scale));
  const h = Math.max(1, Math.round(meta.height * scale));
  const sprite = await sharp(trimmed.data)
    .resize(w, h, { kernel: "nearest" })
    .toBuffer();

  const left = Math.floor((CELL_W - w) / 2);
  const top = Math.floor((CELL_H - h) / 2) + 14;
  return await sharp({
    create: { width: CELL_W, height: CELL_H, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } },
  })
    .composite([{ input: sprite, top, left }])
    .png()
    .toBuffer();
}

async function emptyCell(): Promise<Buffer> {
  return await sharp({
    create: { width: CELL_W, height: CELL_H, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } },
  }).png().toBuffer();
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

const framesRoot = `${reviewDir}/frames`;
fs.rmSync(framesRoot, { recursive: true, force: true });
fs.mkdirSync(framesRoot, { recursive: true });
fs.mkdirSync(reviewDir, { recursive: true });
fs.mkdirSync(assetsPet, { recursive: true });
fs.mkdirSync(petDir, { recursive: true });

const atlasComposites: sharp.OverlayOptions[] = [];
const rowsOut: Array<{ state: string; row: number; frames: object[] }> = [];

for (const [state, row, frameCount, animationName] of ROW_SPECS) {
  const animation = animationsByName.get(animationName);
  if (!animation) throw new Error(`missing animation ${animationName}`);
  const selected = sampleIndices(animation.frame_count, frameCount);
  const stateDir = `${framesRoot}/${state}`;
  fs.mkdirSync(stateDir, { recursive: true });
  const rowFrames = [];
  for (let column = 0; column < selected.length; column++) {
    const sourceFrame = selected[column];
    const imageIndex = animation.frames[sourceFrame].image_index;
    const cell = imageIndex >= 0
      ? await fitToCell(`${acsImageDir}/${String(imageIndex).padStart(3, "0")}.png`)
      : await emptyCell();
    const cellPath = `${stateDir}/${String(column).padStart(2, "0")}.png`;
    await Bun.write(cellPath, cell);
    atlasComposites.push({ input: cell, top: row * CELL_H, left: column * CELL_W });
    rowFrames.push({
      column,
      source_animation: animationName,
      source_frame: sourceFrame + 1,
      image_index: imageIndex,
      cell: path.relative(root, cellPath).replaceAll("\\", "/"),
    });
  }
  rowsOut.push({ state, row, frames: rowFrames });
}

const atlas = await sharp({
  create: { width: ATLAS_W, height: ATLAS_H, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } },
})
  .composite(atlasComposites)
  .png()
  .toBuffer();

const spritesheetPng = `${assetsPet}/spritesheet.png`;
const spritesheetWebp = `${assetsPet}/spritesheet.webp`;
await Bun.write(spritesheetPng, atlas);
await sharp(atlas).webp({ lossless: true, quality: 100, effort: 6 }).toFile(spritesheetWebp);

const labelsSvg = `<svg width="${ATLAS_W}" height="${ATLAS_H}" xmlns="http://www.w3.org/2000/svg">${
  ROW_SPECS.map(([state, row]) => `<text x="4" y="${row * CELL_H + 16}" font-family="monospace" font-size="13" fill="black">${state}</text>`).join("")
}${
  Array.from({ length: COLUMNS + 1 }, (_, c) => `<line x1="${c * CELL_W}" y1="0" x2="${c * CELL_W}" y2="${ATLAS_H}" stroke="rgb(160,160,160)" />`).join("")
}${
  Array.from({ length: ROWS + 1 }, (_, r) => `<line x1="0" y1="${r * CELL_H}" x2="${ATLAS_W}" y2="${r * CELL_H}" stroke="rgb(160,160,160)" />`).join("")
}</svg>`;

const checker = checkerboard(ATLAS_W, ATLAS_H);
await sharp(checker, { raw: { width: ATLAS_W, height: ATLAS_H, channels: 4 } })
  .composite([
    { input: atlas, top: 0, left: 0 },
    { input: Buffer.from(labelsSvg), top: 0, left: 0 },
  ])
  .removeAlpha()
  .png()
  .toFile(`${assetsPet}/contact-sheet.png`);

const petJson = {
  id: "clippy",
  displayName: "Clippy",
  description: "A classic paperclip assistant rebuilt from Microsoft Agent animation frames.",
  spritesheetPath: "spritesheet.webp",
};
await Bun.write(`${assetsPet}/pet.json`, JSON.stringify(petJson, null, 2) + "\n");
await Bun.write(`${petDir}/pet.json`, JSON.stringify(petJson, null, 2) + "\n");
await sharp(atlas).webp({ lossless: true, quality: 100, effort: 6 }).toFile(`${petDir}/spritesheet.webp`);

const review = {
  atlas: path.relative(root, spritesheetPng).replaceAll("\\", "/"),
  spritesheet_webp: path.relative(root, spritesheetWebp).replaceAll("\\", "/"),
  contact_sheet: path.relative(root, `${assetsPet}/contact-sheet.png`).replaceAll("\\", "/"),
  pet_dir: petDir,
  rows: rowsOut,
};
await Bun.write(`${assetsPet}/review.json`, JSON.stringify(review, null, 2) + "\n");
console.log(JSON.stringify(review, null, 2));
