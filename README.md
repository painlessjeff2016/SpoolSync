# SpoolSync

Synchronize **Spoolman** filament inventory into **OrcaSlicer** user filament presets, retaining one preset per filament/color and tracking the selected physical spool ID through `filament_notes`.

Pure Python standard library. **Dry-run by default.**

## Quick start

```bash
python3 spoolman_orca_sync.py --url http://YOUR-SPOOLMAN-HOST:7912
```

Review output, close OrcaSlicer, then run with `--sync`.

```bash
python3 spoolman_orca_sync.py --url http://YOUR-SPOOLMAN-HOST:7912 --sync
```

SpoolSync auto-detects native/Flatpak Orca installations but the default user UUID is specific to the original author's configuration. **Specify `--orca-dir` to point to your own `user/<uuid>/filament` directory**.

## CLI options

- `--orca-dir PATH`: Path to OrcaSlicer user filament presets.
- `--spool "Bambu PLA Basic - Blue=4"`: Select physical spool when there are multiple active spools; repeatable.
- `--sync-nozzle-temp`: Also synchronize nozzle/initial-layer nozzle temps from Spoolman (otherwise preserve existing nozzle tuning).
- `--sync`: Apply proposed changes.
- `--watch SECONDS`: Repeat sync (minimum 60 sec, requires `--sync`); avoid while OrcaSlicer is open, especially with cloud sync enabled.

## Features

- Bambu PLA Basic, Matte, Silk+, Glow, Translucent; Bambu PETG Basic, HF, Matte and Translucent; Flashforge HS PLA, ELEGOO PLA, and other-vendor generic PETG.
- Installed OrcaSlicer parent preset detection, with explicit reported fallback where a dedicated parent is missing.
- Filament colour and textured plate bed temperatures sync for PLA and PETG.
- Physical spool purchase prices normalized per kilogram, or filament price fallback; zero prices are valid.
- Preserves existing preset tuning and start/filament-change G-code.
- Backups under `.spoolman-sync-backups/` when writing changes.

## Archived spools and cloud synchronization

Archived-only filaments are not newly created. Existing cloud-synced presets are **not deleted by SpoolSync**: delete them within OrcaSlicer to let cloud sync record the deletion. Old misclassified presets are also not automatically removed. Review before manually deleting any old profiles in OrcaSlicer.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Back up OrcaSlicer configuration before first use, inspect dry-run output, and confirm temperatures and parent presets match your printer and material.
