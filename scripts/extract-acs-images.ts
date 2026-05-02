#!/usr/bin/env bun
import fs from "node:fs";

const root = `${import.meta.dir}/..`;
const acsPath = `${root}/third-party/clippitMS/CLIPPIT.ACS`;
const wasmPath = `${root}/third-party/decompress.wasm`;
const outDir = `${root}/.out/acs-images`;

const data = fs.readFileSync(acsPath);
const wasmBytes = fs.readFileSync(wasmPath);
const wasm = await WebAssembly.instantiate(wasmBytes, {});
const { memory, agentDecompressWASM } = wasm.instance.exports as {
  memory: WebAssembly.Memory;
  agentDecompressWASM: (a: number, b: number, c: number, d: number) => number;
};

const u8 = (offset: number) => data.readUInt8(offset);
const u16 = (offset: number) => data.readUInt16LE(offset);
const u32 = (offset: number) => data.readUInt32LE(offset);

function ensureMemory(size: number) {
  const pageSize = 65536;
  if (memory.buffer.byteLength >= size) return;
  memory.grow(Math.ceil((size - memory.buffer.byteLength) / pageSize));
}

function decompress(src: Buffer, outputLength: number) {
  ensureMemory(src.length + outputLength);
  const heap = new Uint8Array(memory.buffer);
  heap.fill(0, 0, src.length + outputLength);
  heap.set(src, 0);
  const written = agentDecompressWASM(0, src.length, src.length, outputLength);
  if (written !== outputLength) {
    throw new Error(`decompression failed: ${written} != ${outputLength}`);
  }
  return Buffer.from(heap.slice(src.length, src.length + outputLength));
}

function parseDatablock(offset: number) {
  const compressedLength = u32(offset);
  const uncompressedLength = u32(offset + 4);
  const compressed = compressedLength !== 0;
  const byteLength = compressed ? compressedLength : uncompressedLength;
  const dataOffset = offset + 4;
  return {
    compressed,
    compressedLength,
    uncompressedLength: compressed ? null : uncompressedLength,
    byteLength,
    dataOffset,
    endOffset: dataOffset + byteLength,
    bytes: data.subarray(dataOffset, dataOffset + byteLength),
  };
}

function crc32(bytes: Buffer) {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, payload: Buffer) {
  const typeBytes = Buffer.from(type, "ascii");
  const length = Buffer.alloc(4);
  length.writeUInt32BE(payload.length, 0);
  const checksum = Buffer.alloc(4);
  checksum.writeUInt32BE(crc32(Buffer.concat([typeBytes, payload])), 0);
  return Buffer.concat([length, typeBytes, payload, checksum]);
}

function zlibStore(dataBytes: Buffer) {
  const parts: Buffer[] = [Buffer.from([0x78, 0x01])];
  let offset = 0;
  while (offset < dataBytes.length) {
    const length = Math.min(65535, dataBytes.length - offset);
    const final = offset + length >= dataBytes.length;
    const header = Buffer.alloc(5);
    header.writeUInt8(final ? 1 : 0, 0);
    header.writeUInt16LE(length, 1);
    header.writeUInt16LE(0xffff - length, 3);
    parts.push(header, dataBytes.subarray(offset, offset + length));
    offset += length;
  }

  let a = 1;
  let b = 0;
  for (const byte of dataBytes) {
    a = (a + byte) % 65521;
    b = (b + a) % 65521;
  }
  const adler = Buffer.alloc(4);
  adler.writeUInt32BE(((b << 16) | a) >>> 0, 0);
  parts.push(adler);
  return Buffer.concat(parts);
}

function encodePng(width: number, height: number, rgba: Buffer) {
  const scanlines = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y += 1) {
    const rowOffset = y * (width * 4 + 1);
    scanlines[rowOffset] = 0;
    rgba.copy(scanlines, rowOffset + 1, y * width * 4, (y + 1) * width * 4);
  }

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr.writeUInt8(8, 8);
  ihdr.writeUInt8(6, 9);
  ihdr.writeUInt8(0, 10);
  ihdr.writeUInt8(0, 11);
  ihdr.writeUInt8(0, 12);

  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", zlibStore(scanlines)),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

const characterInfoOffset = u32(4);
const transparentIndex = u8(characterInfoOffset + 32);
const palette: number[][] = [];
{
  let offset = characterInfoOffset + 0x65;
  for (let index = 0; index < 256; index += 1) {
    const b = u8(offset);
    const g = u8(offset + 1);
    const r = u8(offset + 2);
    palette.push([r, g, b, index === transparentIndex ? 0 : 255]);
    offset += 4;
  }
}

const imageInfoOffset = u32(20);
const imageCount = u32(imageInfoOffset);
const imageEntries = [];
fs.rmSync(outDir, { recursive: true, force: true });
fs.mkdirSync(outDir, { recursive: true });

for (let index = 0; index < imageCount; index += 1) {
  const entryOffset = imageInfoOffset + 4 + index * 12;
  const imageOffset = u32(entryOffset);
  const imageBlockLength = u32(entryOffset + 4);
  const checksum = u32(entryOffset + 8);

  let offset = imageOffset;
  const unknown = u8(offset);
  const width = u16(offset + 1);
  const height = u16(offset + 3);
  const compressed = u8(offset + 5) !== 0;
  offset += 6;
  const pixelBlock = parseDatablock(offset);
  offset = pixelBlock.endOffset;
  const regionBlock = parseDatablock(offset);
  offset = regionBlock.endOffset;

  const stride = (width + 3) & 0xfffc;
  const pixelIndices = pixelBlock.compressed
    ? decompress(pixelBlock.bytes, stride * height)
    : Buffer.from(pixelBlock.bytes);
  const rgba = Buffer.alloc(width * height * 4);
  for (let y = 0; y < height; y += 1) {
    const sourceY = height - 1 - y;
    for (let x = 0; x < width; x += 1) {
      const paletteIndex = pixelIndices[sourceY * stride + x];
      const color = palette[paletteIndex];
      const dest = (y * width + x) * 4;
      rgba[dest] = color[0];
      rgba[dest + 1] = color[1];
      rgba[dest + 2] = color[2];
      rgba[dest + 3] = color[3];
    }
  }

  const file = `${String(index).padStart(3, "0")}.png`;
  fs.writeFileSync(`${outDir}/${file}`, encodePng(width, height, rgba));
  imageEntries.push({
    index,
    file,
    offset: imageOffset,
    length: imageBlockLength,
    checksum,
    unknown,
    width,
    height,
    compressed,
    stride,
    pixelBlock: {
      compressed: pixelBlock.compressed,
      compressedLength: pixelBlock.compressedLength,
      uncompressedLength: pixelBlock.uncompressedLength,
      byteLength: pixelBlock.byteLength,
      dataOffset: pixelBlock.dataOffset,
    },
    regionBlock: {
      compressed: regionBlock.compressed,
      compressedLength: regionBlock.compressedLength,
      uncompressedLength: regionBlock.uncompressedLength,
      byteLength: regionBlock.byteLength,
      dataOffset: regionBlock.dataOffset,
    },
    parsedEndOffset: offset,
  });
}

await Bun.write(
  `${outDir}/images.json`,
  JSON.stringify({ transparentIndex, imageCount, images: imageEntries }, null, 2) + "\n",
);
