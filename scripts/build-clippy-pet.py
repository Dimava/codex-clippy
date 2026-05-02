from __future__ import annotations

import json
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ANIMATIONS_MANIFEST = ROOT / ".out" / "animations" / "manifest.json"
ACS_IMAGE_DIR = ROOT / ".out" / "acs-images"
OUT_DIR = ROOT / ".out" / "pet"
PET_DIR = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser() / "pets" / "clippy"

CELL_WIDTH = 192
CELL_HEIGHT = 208
COLUMNS = 8
ROWS = 9
ATLAS_SIZE = (CELL_WIDTH * COLUMNS, CELL_HEIGHT * ROWS)

ROW_SPECS = [
    ("idle", 0, 6, "IDLE1_1"),
    ("running-right", 1, 8, "GESTURERIGHT"),
    ("running-left", 2, 8, "GESTURELEFT"),
    ("waving", 3, 4, "WAVE"),
    ("jumping", 4, 5, "GETATTENTION"),
    ("failed", 5, 8, "ALERT"),
    ("waiting", 6, 6, "IDLESIDETOSIDE"),
    ("running", 7, 6, "PROCESSING"),
    ("review", 8, 6, "CHECKINGSOMETHING"),
]


def load_manifest() -> dict[str, object]:
    if not ANIMATIONS_MANIFEST.exists():
        raise SystemExit("Run scripts/split-clippy-animations.py before building the pet.")
    return json.loads(ANIMATIONS_MANIFEST.read_text(encoding="utf-8"))


def sample_indices(length: int, count: int) -> list[int]:
    if length < 1:
        raise ValueError("cannot sample an empty animation")
    if count == 1:
        return [0]
    if length >= count:
        return [round(i * (length - 1) / (count - 1)) for i in range(count)]
    return [min(i, length - 1) for i in range(count)]


def trim_alpha(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    bbox = rgba.getbbox()
    return rgba.crop(bbox) if bbox else rgba


def fit_to_cell(image: Image.Image) -> Image.Image:
    sprite = trim_alpha(image)
    max_width = 172
    max_height = 160
    scale = min(max_width / sprite.width, max_height / sprite.height, 1.45)
    size = (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale)))
    sprite = sprite.resize(size, Image.Resampling.NEAREST)

    cell = Image.new("RGBA", (CELL_WIDTH, CELL_HEIGHT), (0, 0, 0, 0))
    left = (CELL_WIDTH - sprite.width) // 2
    top = (CELL_HEIGHT - sprite.height) // 2 + 14
    cell.alpha_composite(sprite, (left, top))
    return cell


def checkerboard(size: tuple[int, int], block: int = 16) -> Image.Image:
    image = Image.new("RGBA", size, (255, 255, 255, 255))
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2 == 0:
                draw.rectangle((x, y, x + block - 1, y + block - 1), fill=(230, 230, 230, 255))
    return image


def main() -> None:
    manifest = load_manifest()
    animations = {item["name"]: item for item in manifest["animations"]}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames_root = OUT_DIR / "frames"
    frames_root.mkdir(parents=True, exist_ok=True)
    atlas = Image.new("RGBA", ATLAS_SIZE, (0, 0, 0, 0))
    rows = []

    for state, row, frame_count, animation_name in ROW_SPECS:
        animation = animations[animation_name]
        selected = sample_indices(animation["frame_count"], frame_count)
        state_dir = frames_root / state
        state_dir.mkdir(parents=True, exist_ok=True)
        row_cells = []
        for column, source_frame in enumerate(selected):
            image_index = animation["frames"][source_frame]["image_index"]
            if image_index >= 0:
                with Image.open(ACS_IMAGE_DIR / f"{image_index:03d}.png") as source:
                    cell = fit_to_cell(source)
            else:
                cell = Image.new("RGBA", (CELL_WIDTH, CELL_HEIGHT), (0, 0, 0, 0))
            cell_path = state_dir / f"{column:02d}.png"
            cell.save(cell_path)
            atlas.alpha_composite(cell, (column * CELL_WIDTH, row * CELL_HEIGHT))
            row_cells.append(
                {
                    "column": column,
                    "source_animation": animation_name,
                    "source_frame": source_frame + 1,
                    "image_index": image_index,
                    "cell": str(cell_path.relative_to(ROOT)).replace("\\", "/"),
                }
            )
        rows.append({"state": state, "row": row, "frames": row_cells})

    final_dir = OUT_DIR / "final"
    qa_dir = OUT_DIR / "qa"
    package_dir = OUT_DIR / "package"
    for directory in (final_dir, qa_dir, package_dir, PET_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    spritesheet_png = final_dir / "spritesheet.png"
    spritesheet_webp = final_dir / "spritesheet.webp"
    atlas.save(spritesheet_png)
    atlas.save(spritesheet_webp, format="WEBP", lossless=True, quality=100, method=6)

    contact = checkerboard(ATLAS_SIZE)
    contact.alpha_composite(atlas, (0, 0))
    draw = ImageDraw.Draw(contact)
    for state, row, frame_count, _animation_name in ROW_SPECS:
        y = row * CELL_HEIGHT
        draw.text((4, y + 4), state, fill=(0, 0, 0, 255))
        for column in range(COLUMNS + 1):
            x = column * CELL_WIDTH
            draw.line((x, y, x, y + CELL_HEIGHT), fill=(160, 160, 160, 255))
        draw.line((0, y, ATLAS_SIZE[0], y), fill=(160, 160, 160, 255))
    draw.line((0, ATLAS_SIZE[1] - 1, ATLAS_SIZE[0], ATLAS_SIZE[1] - 1), fill=(160, 160, 160, 255))
    contact.convert("RGB").save(qa_dir / "contact-sheet.png")

    pet_json = {
        "id": "clippy",
        "displayName": "Clippy",
        "description": "A classic paperclip assistant rebuilt from Microsoft Agent animation frames.",
        "spritesheetPath": "spritesheet.webp",
    }
    (package_dir / "pet.json").write_text(json.dumps(pet_json, indent=2) + "\n", encoding="utf-8")
    atlas.save(package_dir / "spritesheet.webp", format="WEBP", lossless=True, quality=100, method=6)
    (PET_DIR / "pet.json").write_text(json.dumps(pet_json, indent=2) + "\n", encoding="utf-8")
    atlas.save(PET_DIR / "spritesheet.webp", format="WEBP", lossless=True, quality=100, method=6)

    review = {
        "atlas": str(spritesheet_png.relative_to(ROOT)).replace("\\", "/"),
        "spritesheet_webp": str(spritesheet_webp.relative_to(ROOT)).replace("\\", "/"),
        "contact_sheet": str((qa_dir / "contact-sheet.png").relative_to(ROOT)).replace("\\", "/"),
        "pet_dir": str(PET_DIR),
        "rows": rows,
    }
    (qa_dir / "review.json").write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(review, indent=2))


if __name__ == "__main__":
    main()
