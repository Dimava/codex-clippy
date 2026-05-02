# Codex Clippy

This repo contains a copied Clippy spritesheet and a row-based animation splitter.

The source image is `clippy-spritesheet.png`. It uses a regular `22 x 41` grid
of `124 x 93` frames with a magenta background key.

Generated files are written to `.out/animations/`:

- `apng/animation-XX.png`: animated PNG files, one per detected row.
- `strips/animation-XX-strip.png`: transparent horizontal strips.
- `sheets/animation-XX-sheet.png`: 5-column contact sheets for easier review.
- `manifest.json`: grid metadata and output file list.
- `preview.html`: browser preview for scanning the APNG files and sheets.

Regenerate the split files with:

```powershell
python scripts/split-clippy-animations.py
```
