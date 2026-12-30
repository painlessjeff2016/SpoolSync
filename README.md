# SpoolSync

Synchronize **Spoolman** filament inventory into **OrcaSlicer** user filament presets, retaining one preset per filament/color and tracking the selected physical spool ID through `filament_notes`.

Python 3.11+ (standard library only). **Dry-run by default.**

## Debian / Ubuntu installation

Download the `.deb` from [Releases](https://github.com/painlessjeff2016/SpoolSync/releases) (when available), or from the `spoolsync-deb` artifact of a successful GitHub Actions run. Extract the Actions ZIP first if applicable. Install the package using APT:

```bash
sudo apt install ./spoolsync_0.1.0_all.deb
```

Requires Debian/Ubuntu with Python 3.11 or newer (e.g. Debian 12/13). The package is architecture-independent and uses the system Python; no virtual environment or pip is needed. It installs `/usr/bin/spoolsync` and a configuration example under `/usr/share/doc/spoolsync/`. Run as your normal desktop user, **not with sudo**. Your existing per-user config remains untouched during install, upgrade and removal.

For first-time configuration after installation:

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/spoolsync"
cp -n /usr/share/doc/spoolsync/config.example.toml "${XDG_CONFIG_HOME:-$HOME/.config}/spoolsync/config.toml"
```

Edit `config.toml` as described below. Then run `spoolsync` to preview, and `spoolsync --sync` with OrcaSlicer closed to apply. `spoolsync --version` shows the installed version. Remove the package with `sudo apt remove spoolsync` (your user config is kept).

## Quick start from source

Copy the example configuration into your local config directory:

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/spoolsync"
cp -n config.example.toml "${XDG_CONFIG_HOME:-$HOME/.config}/spoolsync/config.toml"
```

Edit the local file to set your Spoolman URL. With a single OrcaSlicer user preset directory, automatic discovery is sufficient. If there are multiple candidates, set `installation` (native or flatpak), `user_uuid` (the directory name under `user/`, including `default` for a local profile), or the explicit `filament_dir`. SpoolSync refuses to guess between multiple candidates.

Run a dry-run, review the output, then close OrcaSlicer before applying:

```bash
python3 spoolman_orca_sync.py
python3 spoolman_orca_sync.py --sync
```

Configuration stays on your machine. Command-line options override config settings; an explicit `--orca-dir` overrides all directory discovery. CLI-only use with `--url` and `--orca-dir` still works. Writes always require an explicit `--sync` (including watch mode).

## CLI options

- `--config PATH`: Use an alternative TOML file.
- `--url URL`: Override the configured Spoolman URL.
- `--orca-dir PATH`: Path to OrcaSlicer user filament presets.
- `--spool "Bambu PLA Basic - Blue=4"`: Select physical spool when there are multiple active spools; repeatable.
- `--sync-bed-temp` / `--no-sync-bed-temp`: Override textured bed temperature sync (default on).
- `--sync-nozzle-temp` / `--no-sync-nozzle-temp`: Also synchronize nozzle/initial-layer nozzle temps from Spoolman (otherwise preserve existing nozzle tuning).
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

## Build the Debian package

On Debian or Ubuntu with Python 3.11+ and `dpkg-deb` installed:

```bash
sh scripts/build-deb.sh
```

The package is written to `dist/`. No root privileges are required to build. The package version comes from `spoolsync --version` (the version in the Python source). The GitHub Actions workflow runs the tests, builds the `.deb`, installs it for a CLI smoke test, and uploads the package as an artifact. To publish a release, push a `v` tag matching the source version (e.g. `v0.1.0`); the workflow publishes the verified package after tests succeed.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Back up OrcaSlicer configuration before first use, inspect dry-run output, and confirm temperatures and parent presets match your printer and material.
