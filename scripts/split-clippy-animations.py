from __future__ import annotations

import json
import math
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHEET = ROOT / "clippy-spritesheet.png"
ACS_FILE = ROOT / ".out" / "source" / "CLIPPIT.ACS"
ACS_IMAGE_DIR = ROOT / ".out" / "acs-images"
OUT_DIR = ROOT / ".out" / "animations"
APNG_DIR = OUT_DIR / "apng"
STRIP_DIR = OUT_DIR / "strips"
SHEET_DIR = OUT_DIR / "sheets"

CELL_WIDTH = 124
CELL_HEIGHT = 93
COLS = 22
ROWS = 41
BACKGROUND = (255, 0, 255, 255)
SHEET_COLS = 8


@dataclass
class Frame:
    image_index: int
    duration_cs: int


@dataclass
class Animation:
    name: str
    transition: int
    return_animation: str
    frames: list[Frame]


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def u8(self, offset: int) -> int:
        return self.data[offset]

    def u16(self, offset: int) -> int:
        return struct.unpack_from("<H", self.data, offset)[0]

    def s16(self, offset: int) -> int:
        return struct.unpack_from("<h", self.data, offset)[0]

    def u32(self, offset: int) -> int:
        return struct.unpack_from("<I", self.data, offset)[0]

    def string(self, offset: int) -> tuple[str, int]:
        length = self.u32(offset)
        offset += 4
        if length == 0:
            return "", offset
        value = self.data[offset : offset + length * 2].decode("utf-16le")
        return value, offset + (length + 1) * 2


def parse_acs(path: Path) -> list[Animation]:
    if not path.exists():
        raise SystemExit(
            f"Missing {path}. Extract C:/Users/Dimava/Downloads/clippitMS.zip to .out/source first."
        )

    reader = Reader(path.read_bytes())
    if reader.u32(0) != 0xABCDABC3:
        raise SystemExit(f"{path} is not an ACS v2 file")

    animation_list_offset = reader.u32(12)
    animation_count = reader.u32(animation_list_offset)
    offset = animation_list_offset + 4
    locators = []
    for _ in range(animation_count):
        name, offset = reader.string(offset)
        info_offset = reader.u32(offset)
        info_size = reader.u32(offset + 4)
        offset += 8
        locators.append((name, info_offset, info_size))

    animations = []
    for name, info_offset, info_size in locators:
        end = info_offset + info_size
        offset = info_offset
        uppercase_name, offset = reader.string(offset)
        transition = reader.u8(offset)
        offset += 1
        return_animation, offset = reader.string(offset)
        frame_count = reader.u16(offset)
        offset += 2

        frames = []
        for _ in range(frame_count):
            image_count = reader.u16(offset)
            offset += 2
            frame_images = []
            for _ in range(image_count):
                image_index = reader.u32(offset)
                x_offset = reader.s16(offset + 4)
                y_offset = reader.s16(offset + 6)
                offset += 8
                if x_offset != 0 or y_offset != 0:
                    raise SystemExit(
                        f"{name} uses image offsets that this sheet-based renderer cannot compose"
                    )
                frame_images.append(image_index)

            if len(frame_images) > 1:
                raise SystemExit(f"{name} has a frame with {len(frame_images)} images")

            offset += 2
            duration_cs = reader.u16(offset)
            offset += 2
            offset += 2

            branch_count = reader.u8(offset)
            offset += 1 + branch_count * 4

            overlay_count = reader.u8(offset)
            offset += 1
            for _ in range(overlay_count):
                has_region = reader.u8(offset + 5)
                offset += 14
                if has_region:
                    region_size = reader.u32(offset)
                    offset += 4 + region_size

            frames.append(Frame(frame_images[0] if frame_images else -1, duration_cs))

        if offset != end:
            raise SystemExit(f"{name} parse ended at {offset:#x}; expected {end:#x}")

        animations.append(Animation(uppercase_name or name, transition, return_animation, frames))

    return animations


def keyed_transparent(frame: Image.Image) -> Image.Image:
    rgba = frame.convert("RGBA")
    pixels = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            if pixels[x, y] == BACKGROUND:
                pixels[x, y] = (255, 0, 255, 0)
    return rgba


def load_image_table() -> list[Image.Image]:
    subprocess.run(
        ["node", str(ROOT / "scripts" / "extract-acs-images.mjs")],
        cwd=ROOT,
        check=True,
    )
    return [
        Image.open(ACS_IMAGE_DIR / f"{index:03d}.png").convert("RGBA")
        for index in range(COLS * ROWS)
    ]


def load_image_metadata() -> list[dict[str, object]]:
    metadata_path = ACS_IMAGE_DIR / "images.json"
    return json.loads(metadata_path.read_text(encoding="utf-8"))["images"]


def checkerboard(size: tuple[int, int], block: int = 16) -> Image.Image:
    image = Image.new("RGBA", size, (255, 255, 255, 255))
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2 == 0:
                draw.rectangle((x, y, x + block - 1, y + block - 1), fill=(230, 230, 230, 255))
    return image


def filename_stem(start: int, end: int, name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")
    return f"{start:03d}-{end:03d}-{slug}"


def save_apng(path: Path, frames: list[Image.Image], durations_ms: list[int]) -> None:
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=durations_ms,
        loop=0,
        disposal=2,
    )


def save_strip(path: Path, frames: list[Image.Image]) -> None:
    strip = Image.new("RGBA", (len(frames) * CELL_WIDTH, CELL_HEIGHT), (255, 0, 255, 0))
    for index, frame in enumerate(frames):
        strip.alpha_composite(frame, (index * CELL_WIDTH, 0))
    strip.save(path)


def save_sheet(path: Path, frames: list[Image.Image], cols: int = SHEET_COLS) -> None:
    rows = math.ceil(len(frames) / cols)
    sheet = checkerboard((cols * CELL_WIDTH, rows * CELL_HEIGHT))
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        x = index % cols * CELL_WIDTH
        y = index // cols * CELL_HEIGHT
        sheet.alpha_composite(frame, (x, y))
        draw.text((x + 2, y + 2), f"{index + 1}", fill=(0, 0, 0, 255))
    sheet.convert("RGB").save(path)


def render_preview(records: list[dict[str, object]]) -> str:
    nav = "\n".join(
        f'      <a href="#{record["stem"]}">{record["start_frame"]:03d}-{record["end_frame"]:03d}</a>'
        for record in records
    )
    clips = "\n".join(
        f'      <article class="clip" id="{record["stem"]}">'
        f'<header><a href="#{record["stem"]}">{record["start_frame"]:03d}-{record["end_frame"]:03d}</a>'
        f'<strong>{record["name"]}</strong><span>{record["frame_count"]} frames, '
        f'{record["duration_ms"]} ms</span></header>'
        f'<div class="durations">durations: {record["duration_summary"]}</div>'
        f'<details><summary>raw ACS JSON</summary><pre>{record["raw_json"]}</pre></details>'
        f'<div class="media"><div class="playback"><img src="apng/{record["apng_file"]}" '
        f'alt="{record["name"]}"><a href="apng/{record["apng_file"]}">apng</a>'
        f'<a href="strips/{record["strip_file"]}">strip</a>'
        f'<a href="sheets/{record["sheet_file"]}">sheet</a></div>'
        f'<img class="sheet" src="sheets/{record["sheet_file"]}" alt="{record["name"]} frames"></div>'
        f"</article>"
        for record in records
    )
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Clippy ACS Animations</title>
    <style>
      :root {{
        color-scheme: light;
        --border: #d7d7d7;
        --panel: #fff;
        --muted: #666;
      }}

      body {{
        margin: 0;
        background: #f5f5f5;
        color: #222;
        font-family: system-ui, sans-serif;
      }}

      .top {{
        position: sticky;
        top: 0;
        z-index: 1;
        padding: 14px 20px 12px;
        background: rgba(245, 245, 245, 0.96);
        border-bottom: 1px solid var(--border);
      }}

      h1 {{
        margin: 0 0 10px;
        font-size: 20px;
        font-weight: 650;
      }}

      nav {{
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }}

      nav a,
      .playback a {{
        color: #1f4d7a;
        text-decoration: none;
      }}

      nav a {{
        padding: 2px 6px;
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 4px;
        font-size: 12px;
      }}

      .clips {{
        display: flex;
        flex-direction: column;
        gap: 14px;
        padding: 20px;
      }}

      .clip {{
        margin: 0;
        padding: 12px;
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 6px;
      }}

      header {{
        display: flex;
        align-items: baseline;
        gap: 10px;
        margin-bottom: 6px;
      }}

      header a {{
        color: #1f4d7a;
        font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
        font-size: 13px;
        text-decoration: none;
      }}

      header strong {{
        font-size: 15px;
      }}

      header span,
      .durations {{
        color: var(--muted);
        font-size: 13px;
      }}

      .durations {{
        margin-bottom: 10px;
        font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      }}

      details {{
        margin: 0 0 10px;
      }}

      summary {{
        cursor: pointer;
        color: #1f4d7a;
        font-size: 13px;
      }}

      pre {{
        max-height: 260px;
        overflow: auto;
        padding: 10px;
        background: #f7f7f7;
        border: 1px solid var(--border);
        border-radius: 4px;
        font-size: 12px;
      }}

      .media {{
        display: flex;
        align-items: flex-start;
        gap: 14px;
      }}

      .playback {{
        width: 124px;
        flex: 0 0 auto;
      }}

      .playback img {{
        display: block;
        width: 124px;
        height: 93px;
        margin-bottom: 8px;
        background:
          linear-gradient(45deg, #ddd 25%, transparent 25%),
          linear-gradient(-45deg, #ddd 25%, transparent 25%),
          linear-gradient(45deg, transparent 75%, #ddd 75%),
          linear-gradient(-45deg, transparent 75%, #ddd 75%);
        background-color: #fff;
        background-position: 0 0, 0 8px, 8px -8px, -8px 0;
        background-size: 16px 16px;
      }}

      .playback a {{
        display: inline-block;
        margin-right: 8px;
        font-size: 12px;
      }}

      .sheet {{
        width: 992px;
        max-width: calc(100vw - 210px);
        height: auto;
        border: 1px solid var(--border);
      }}

      @media (max-width: 760px) {{
        .media {{
          display: block;
        }}

        .playback {{
          width: auto;
          margin-bottom: 10px;
        }}

        .sheet {{
          max-width: 100%;
        }}
      }}
    </style>
  </head>
  <body>
    <section class="top">
      <h1>Clippy ACS Animations</h1>
      <nav>
{nav}
      </nav>
    </section>
    <main class="clips">
{clips}
    </main>
  </body>
</html>
"""


def duration_summary(durations_ms: list[int]) -> str:
    runs = []
    start = 0
    for index in range(1, len(durations_ms) + 1):
        if index == len(durations_ms) or durations_ms[index] != durations_ms[start]:
            length = index - start
            suffix = f"x{length}" if length > 1 else ""
            runs.append(f"{durations_ms[start]}{suffix}")
            start = index
    return ", ".join(runs)


def main() -> None:
    animations = parse_acs(ACS_FILE)
    image_table = load_image_table()
    image_metadata = load_image_metadata()

    for directory in (APNG_DIR, STRIP_DIR, SHEET_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    records = []
    global_frame = 1
    for animation in animations:
        start = global_frame
        end = start + len(animation.frames) - 1
        stem = filename_stem(start, end, animation.name)
        frames = [
            image_table[frame.image_index]
            if frame.image_index >= 0
            else Image.new("RGBA", (CELL_WIDTH, CELL_HEIGHT), (255, 0, 255, 0))
            for frame in animation.frames
        ]
        durations_ms = [max(10, frame.duration_cs * 10) for frame in animation.frames]

        apng_path = APNG_DIR / f"{stem}.png"
        strip_path = STRIP_DIR / f"{stem}-strip.png"
        sheet_path = SHEET_DIR / f"{stem}-sheet.png"
        save_apng(apng_path, frames, durations_ms)
        save_strip(strip_path, frames)
        save_sheet(sheet_path, frames)

        frame_records = []
        for frame_number, frame in enumerate(animation.frames, start=1):
            frame_records.append(
                {
                    "frame": frame_number,
                    "image_index": frame.image_index,
                    "duration_cs": frame.duration_cs,
                    "duration_ms": max(10, frame.duration_cs * 10),
                    "image": image_metadata[frame.image_index] if frame.image_index >= 0 else None,
                }
            )
        record = {
            "name": animation.name,
            "stem": stem,
            "start_frame": start,
            "end_frame": end,
            "frame_count": len(frames),
            "duration_ms": sum(durations_ms),
            "duration_summary": duration_summary(durations_ms),
            "transition": animation.transition,
            "return_animation": animation.return_animation,
            "apng_file": apng_path.name,
            "strip_file": strip_path.name,
            "sheet_file": sheet_path.name,
            "image_indices": [frame.image_index for frame in animation.frames],
            "durations_ms": durations_ms,
            "frames": frame_records,
        }
        record["raw_json"] = json.dumps(
            {
                "name": record["name"],
                "transition": record["transition"],
                "return_animation": record["return_animation"],
                "frames": record["frames"],
            },
            indent=2,
        )
        records.append(record)
        global_frame = end + 1

    manifest = {
        "source_sheet": SOURCE_SHEET.name,
        "source_acs": str(ACS_FILE.relative_to(ROOT)).replace("\\", "/"),
        "source_size": [COLS * CELL_WIDTH + 1, ROWS * CELL_HEIGHT],
        "background": "#ff00ff",
        "grid": {
            "columns": COLS,
            "rows": ROWS,
            "cell_width": CELL_WIDTH,
            "cell_height": CELL_HEIGHT,
        },
        "timing_source": "Microsoft Agent ACS frame durations, in centiseconds",
        "review_sheet_columns": SHEET_COLS,
        "animations": records,
    }
    html = render_preview(records)
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "index.html").write_text(html, encoding="utf-8")
    (OUT_DIR / "preview.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
