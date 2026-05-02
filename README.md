# Codex Clippy

This repo contains a copied Clippy spritesheet and a Microsoft Agent ACS-based
animation splitter.

The source image is `clippy-spritesheet.png`. It uses a regular `22 x 41` grid
of `124 x 93` image-table entries with a magenta background key. The animation
names, frame order, repeated frames, and frame durations come from `CLIPPIT.ACS`
extracted to `.out/source/CLIPPIT.ACS`.

Generated files are written to `.out/animations/`:

- `apng/*.png`: animated PNG files, one per ACS animation.
- `strips/*-strip.png`: transparent horizontal strips.
- `sheets/*-sheet.png`: 8-column contact sheets for easier review.
- `manifest.json`: grid metadata and output file list.
- `index.html`: browser preview for scanning every APNG and review sheet.

Regenerate the split files with:

```powershell
New-Item -ItemType Directory -Force .out/source
tar -xf C:\Users\Dimava\Downloads\clippitMS.zip -C .out/source
Copy-Item .out/decompress.wasm .out/source/decompress.wasm
python scripts/split-clippy-animations.py
python scripts/build-clippy-pet.py
```

`decompress.wasm` is the Microsoft Agent image decompressor from
`computernewb/MSAgent-Chat`; it is kept in `.out/source/` with the local ACS
input because `.out/` is ignored.

`build-clippy-pet.py` maps selected ACS animations into the Codex pet atlas
states and installs the custom pet package at:

```text
${CODEX_HOME:-$HOME/.codex}/pets/clippy/
```
