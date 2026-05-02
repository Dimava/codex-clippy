from __future__ import annotations

import json
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "clippy-spritesheet.png"
OUT_DIR = ROOT / "animations"
APNG_DIR = OUT_DIR / "apng"
STRIP_DIR = OUT_DIR / "strips"

CELL_WIDTH = 124
CELL_HEIGHT = 93
COLS = 22
ROWS = 41
BACKGROUND = (255, 0, 255, 255)
FRAME_DURATION_MS = 80


def with_transparency(frame: Image.Image) -> Image.Image:
    rgba = frame.convert("RGBA")
    pixels = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            if pixels[x, y] == BACKGROUND:
                pixels[x, y] = (255, 0, 255, 0)
    return rgba


def main() -> None:
    image = Image.open(SOURCE).convert("RGBA")
    expected_size = (COLS * CELL_WIDTH + 1, ROWS * CELL_HEIGHT)
    if image.size != expected_size:
        raise SystemExit(f"Unexpected source size {image.size}; expected {expected_size}")

    APNG_DIR.mkdir(parents=True, exist_ok=True)
    STRIP_DIR.mkdir(parents=True, exist_ok=True)

    manifest = {
        "source": SOURCE.name,
        "source_size": list(image.size),
        "background": "#ff00ff",
        "grid": {
            "columns": COLS,
            "rows": ROWS,
            "cell_width": CELL_WIDTH,
            "cell_height": CELL_HEIGHT,
        },
        "assumption": (
            "The sheet is split by continuous grid rows. Each exported animation "
            "contains 22 left-to-right frames from one row."
        ),
        "frame_duration_ms": FRAME_DURATION_MS,
        "animations": [],
    }

    for row in range(ROWS):
        frames: list[Image.Image] = []
        for col in range(COLS):
            box = (
                col * CELL_WIDTH,
                row * CELL_HEIGHT,
                (col + 1) * CELL_WIDTH,
                (row + 1) * CELL_HEIGHT,
            )
            frames.append(with_transparency(image.crop(box)))

        stem = f"animation-{row:02d}"
        apng_path = APNG_DIR / f"{stem}.png"
        strip_path = STRIP_DIR / f"{stem}-strip.png"

        frames[0].save(
            apng_path,
            save_all=True,
            append_images=frames[1:],
            duration=FRAME_DURATION_MS,
            loop=0,
            disposal=2,
        )

        strip = Image.new("RGBA", (COLS * CELL_WIDTH, CELL_HEIGHT), (255, 0, 255, 0))
        for col, frame in enumerate(frames):
            strip.alpha_composite(frame, (col * CELL_WIDTH, 0))
        strip.save(strip_path)

        manifest["animations"].append(
            {
                "name": stem,
                "row": row,
                "frames": COLS,
                "apng": str(apng_path.relative_to(ROOT)).replace("\\", "/"),
                "strip": str(strip_path.relative_to(ROOT)).replace("\\", "/"),
            }
        )

    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
