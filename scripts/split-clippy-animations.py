from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "clippy-spritesheet.png"
OUT_DIR = ROOT / ".out" / "animations"
APNG_DIR = OUT_DIR / "apng"
STRIP_DIR = OUT_DIR / "strips"
SHEET_DIR = OUT_DIR / "sheets"
PAGES_DIR = OUT_DIR / "numbered-pages"

CELL_WIDTH = 124
CELL_HEIGHT = 93
COLS = 22
ROWS = 41
BACKGROUND = (255, 0, 255, 255)
FRAME_DURATION_MS = 80
SHEET_COLS = 8
PAGE_COLS = 5
PAGE_ROWS = 5
LABEL_HEIGHT = 16


CLIPS = [
    (1, 15, "greeting"),
    (16, 57, "big-eyes"),
    (58, 66, "fan-fold"),
    (67, 103, "clipboard"),
    (104, 110, "point"),
    (111, 153, "reading"),
    (154, 183, "tornado"),
    (184, 207, "idle-blink"),
    (208, 213, "peek-down"),
    (214, 263, "paper-plane"),
    (264, 274, "step-onto-scroll"),
    (275, 309, "trumpet"),
    (310, 326, "idle-look"),
    (327, 330, "magnifier-pop"),
    (331, 345, "idle-scan"),
    (346, 358, "headphones"),
    (359, 366, "write"),
    (367, 379, "tear-paper"),
    (380, 381, "reset"),
    (382, 386, "glasses-drop"),
    (387, 398, "tiny-on-page"),
    (399, 407, "side-look"),
    (408, 414, "walk"),
    (415, 422, "stack-paper"),
    (423, 428, "glasses-read"),
    (429, 443, "bend"),
    (444, 450, "flatten"),
    (451, 457, "idle-blink"),
    (458, 485, "sleep"),
    (486, 500, "idle-loop"),
    (501, 506, "loop-body"),
    (507, 515, "atom"),
    (516, 520, "idle-shift"),
    (521, 540, "pencil-note"),
    (541, 548, "paper-only"),
    (549, 554, "glasses-on-page"),
    (555, 576, "idle-blink"),
    (577, 585, "magnifier"),
    (586, 600, "idle-look"),
    (601, 616, "headphones"),
    (617, 631, "write"),
    (632, 655, "tear-paper"),
    (656, 675, "glasses-on-page"),
    (676, 707, "stack-paper"),
    (708, 725, "idle-wobble"),
    (726, 750, "flatten"),
    (751, 758, "idle-blink"),
    (759, 804, "sleep"),
    (805, 816, "idle-loop"),
    (817, 825, "megaphone"),
    (826, 846, "atom"),
    (847, 853, "grab-note"),
    (854, 879, "pencil-note"),
    (880, 886, "grab-paper"),
    (887, 898, "glasses-on-page"),
    (899, 902, "idle-end"),
]


def keyed_transparent(frame: Image.Image) -> Image.Image:
    rgba = frame.convert("RGBA")
    pixels = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            if pixels[x, y] == BACKGROUND:
                pixels[x, y] = (255, 0, 255, 0)
    return rgba


def load_frames() -> list[Image.Image]:
    image = Image.open(SOURCE).convert("RGBA")
    expected_size = (COLS * CELL_WIDTH + 1, ROWS * CELL_HEIGHT)
    if image.size != expected_size:
        raise SystemExit(f"Unexpected source size {image.size}; expected {expected_size}")

    frames = []
    for row in range(ROWS):
        for col in range(COLS):
            box = (
                col * CELL_WIDTH,
                row * CELL_HEIGHT,
                (col + 1) * CELL_WIDTH,
                (row + 1) * CELL_HEIGHT,
            )
            frames.append(keyed_transparent(image.crop(box)))
    return frames


def save_apng(path: Path, frames: list[Image.Image]) -> None:
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=FRAME_DURATION_MS,
        loop=0,
        disposal=2,
    )


def save_strip(path: Path, frames: list[Image.Image]) -> None:
    strip = Image.new("RGBA", (len(frames) * CELL_WIDTH, CELL_HEIGHT), (255, 0, 255, 0))
    for index, frame in enumerate(frames):
        strip.alpha_composite(frame, (index * CELL_WIDTH, 0))
    strip.save(path)


def checkerboard(size: tuple[int, int], block: int = 16) -> Image.Image:
    image = Image.new("RGBA", size, (255, 255, 255, 255))
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2 == 0:
                draw.rectangle((x, y, x + block - 1, y + block - 1), fill=(230, 230, 230, 255))
    return image


def save_sheet(path: Path, frames: list[Image.Image], cols: int = SHEET_COLS) -> None:
    rows = math.ceil(len(frames) / cols)
    sheet = checkerboard((cols * CELL_WIDTH, rows * CELL_HEIGHT))
    for index, frame in enumerate(frames):
        x = index % cols * CELL_WIDTH
        y = index // cols * CELL_HEIGHT
        sheet.alpha_composite(frame, (x, y))
    sheet.convert("RGB").save(path)


def save_numbered_pages(frames: list[Image.Image]) -> None:
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    page_size = PAGE_COLS * PAGE_ROWS
    for start in range(0, len(frames), page_size):
        page_frames = frames[start : start + page_size]
        page = checkerboard((PAGE_COLS * CELL_WIDTH, PAGE_ROWS * (CELL_HEIGHT + LABEL_HEIGHT)))
        draw = ImageDraw.Draw(page)
        for index, frame in enumerate(page_frames):
            x = index % PAGE_COLS * CELL_WIDTH
            y = index // PAGE_COLS * (CELL_HEIGHT + LABEL_HEIGHT)
            page.alpha_composite(frame, (x, y + LABEL_HEIGHT))
            draw.text((x + 2, y + 1), f"{start + index + 1:03d}", fill=(0, 0, 0, 255))
        end = start + len(page_frames)
        page.convert("RGB").save(PAGES_DIR / f"page-{start + 1:03d}-{end:03d}.png")


def render_preview(animations: list[dict[str, object]]) -> str:
    figures = "\n".join(
        f'      <article class="clip" id="{item["file"][:-4]}">'
        f'<header><a href="#{item["file"][:-4]}">{item["start"]:03d}-{item["end"]:03d}</a>'
        f'<strong>{item["name"]}</strong><span>{item["frames"]} frames</span></header>'
        f'<div class="media"><div class="playback"><img src="apng/{item["file"]}" alt="{item["name"]}">'
        f'<a href="apng/{item["file"]}">apng</a><a href="strips/{item["strip_file"]}">strip</a>'
        f'<a href="sheets/{item["sheet_file"]}">sheet</a></div>'
        f'<img class="sheet" src="sheets/{item["sheet_file"]}" alt="{item["name"]} frames"></div>'
        f'</article>'
        for item in animations
    )
    nav = "\n".join(
        f'      <a href="#{item["file"][:-4]}">{item["start"]:03d}-{item["end"]:03d}</a>'
        for item in animations
    )
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Clippy Animation Splits</title>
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
        margin-bottom: 10px;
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

      header span {{
        color: var(--muted);
        font-size: 13px;
      }}

      .media {{
        display: flex;
        align-items: flex-start;
        gap: 14px;
      }}

      img {{
        image-rendering: auto;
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
      <h1>Clippy Animation Splits</h1>
      <nav>
{nav}
      </nav>
    </section>
    <main class="clips">
{figures}
    </main>
  </body>
</html>
"""


def main() -> None:
    frames = load_frames()
    for directory in (APNG_DIR, STRIP_DIR, SHEET_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    save_numbered_pages(frames)

    animations = []
    for start, end, name in CLIPS:
        clip_frames = frames[start - 1 : end]
        stem = f"{start:03d}-{end:03d}-{name}"
        apng_path = APNG_DIR / f"{stem}.png"
        strip_path = STRIP_DIR / f"{stem}-strip.png"
        sheet_path = SHEET_DIR / f"{stem}-sheet.png"

        save_apng(apng_path, clip_frames)
        save_strip(strip_path, clip_frames)
        save_sheet(sheet_path, clip_frames)

        animations.append(
            {
                "name": name,
                "start": start,
                "end": end,
                "frames": len(clip_frames),
                "file": apng_path.name,
                "strip_file": strip_path.name,
                "sheet_file": sheet_path.name,
            }
        )

    manifest = {
        "source": SOURCE.name,
        "source_size": [COLS * CELL_WIDTH + 1, ROWS * CELL_HEIGHT],
        "background": "#ff00ff",
        "grid": {
            "columns": COLS,
            "rows": ROWS,
            "cell_width": CELL_WIDTH,
            "cell_height": CELL_HEIGHT,
        },
        "assumption": "The sheet is read as one continuous left-to-right, top-to-bottom frame stream.",
        "frame_duration_ms": FRAME_DURATION_MS,
        "review_sheet_columns": SHEET_COLS,
        "animations": animations,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    html = render_preview(animations)
    (OUT_DIR / "index.html").write_text(html, encoding="utf-8")
    (OUT_DIR / "preview.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
