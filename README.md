# Codex Clippy

This repo contains a copied Clippy spritesheet and row-based animation exports.

The source image is `clippy-spritesheet.png`. It uses a regular `22 x 41` grid
of `124 x 93` frames with a magenta background key.

Generated files:

- `animations/apng/animation-XX.png`: animated PNG files, one per detected row.
- `animations/strips/animation-XX-strip.png`: transparent horizontal strips.
- `animations/manifest.json`: grid metadata and output file list.
- `animations/preview.html`: browser preview for scanning the APNG files.

Regenerate the split files with:

```powershell
python scripts/split-clippy-animations.py
```
