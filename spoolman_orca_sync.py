#!/usr/bin/env python3
"""Synchronize Spoolman inventory with OrcaSlicer user filament presets.

Dry run by default. Standard-library only. Physical spool IDs live in filament_notes.
No printer G-code is changed.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "0.1.0"

PARENTS = {
    "Bambu PLA Basic": "Bambu PLA Basic @System",
    "Bambu PLA Glow": "Bambu PLA Glow @System",
    "Bambu PLA Translucent": "Bambu PLA Translucent @System",
    "Bambu PLA Matte": "Bambu PLA Matte @System",
    "Bambu PLA Silk+": "Bambu PLA Silk+ @System",
    "Bambu PETG Basic": "Bambu PETG Basic @System",
    "Bambu PETG HF": "Bambu PETG HF @System",
    "Bambu PETG Translucent": "Bambu PETG Translucent @System",
    "Bambu PETG Matte": "Bambu PETG Matte @System",
    "Generic PETG": "Generic PETG @System",
    "Flashforge HS PLA": "Flashforge HS PLA",
    "ELEGOO PLA": "Generic PLA @System",
}
FALLBACKS = {
    "Bambu PLA Translucent @System": "Bambu PLA Basic @System",
    "Bambu PETG Matte @System": "Bambu PETG Basic @System",
}
MARKER = "spoolman-orca-sync-managed-v2"
INFO = "sync_info = create\nuser_id = \nsetting_id = \nbase_id = GFSA04\nupdated_time = {timestamp}\n"


def resolve(f):
    vendor = (f.get("vendor") or {}).get("name", "").strip()
    name = (f.get("name") or "").strip()
    material = (f.get("material") or "").strip().upper()
    if vendor.casefold() == "bambu lab" and material == "PLA":
        match = re.match(r"^(Silk\+|Matte|Basic|Glow|Translucent)\s+(.+)$", name, flags=re.I)
        if match:
            variant, colour = match.group(1).casefold(), match.group(2).strip()
            family = {
                "glow": "Bambu PLA Glow",
                "translucent": "Bambu PLA Translucent",
                "silk+": "Bambu PLA Silk+",
                "matte": "Bambu PLA Matte",
                "basic": "Bambu PLA Basic",
            }[variant]
        else:
            unknown = re.match(
                r"^(Silk(?:\s|$)|Silk\s*Plus(?:\s|$)|Tough(?:\s|$)|Metal(?:\s|$)|Marble(?:\s|$)|Glow(?:\s|$)|Galaxy(?:\s|$)|Aero(?:\s|$)|Wood(?:\s|$)|Sparkle(?:\s|$)|CF(?:\s|$))",
                name, re.I
            )
            if unknown:
                print(f"WARNING unmapped Bambu PLA variant: {name!r}; skipping instead of using Basic")
                return None
            family, colour = "Bambu PLA Basic", name
    elif vendor.casefold() == "bambu lab" and material == "PETG":
        match = re.match(r"^(Translucent|Matte|Basic|HF)\s+(.+)$", name, re.I)
        if match:
            variant, colour = match.group(1).casefold(), match.group(2).strip()
            family = {
                "translucent": "Bambu PETG Translucent",
                "matte": "Bambu PETG Matte",
                "basic": "Bambu PETG Basic",
                "hf": "Bambu PETG HF",
            }[variant]
        else:
            if re.match(r"^(CF|GF|Metal|Glow|Support|Rapid|High.Speed|HT|Tough)(?:\s|[-+]|$)", name, re.I):
                print(f"WARNING unmapped Bambu PETG variant: {name!r}; skipping")
                return None
            if name.casefold() == "clear":
                family, colour = "Bambu PETG Translucent", name
            else:
                print(f"WARNING ambiguous Bambu PETG family: {name!r}; using branded Basic fallback")
                family, colour = "Bambu PETG Basic", name
    elif vendor.casefold() == "flashforge" and material == "PLA":
        family, colour = "Flashforge HS PLA", re.sub(r"^PLA\s*-\s*", "", name, flags=re.I)
    elif vendor.upper() == "ELEGOO" and material == "PLA":
        family, colour = "ELEGOO PLA", name
    elif material == "PETG":
        family, colour = "Generic PETG", f"{vendor} {name}".strip()
    else:
        return None
    if not colour or any(x in colour for x in ("/", "\\", "\n", "\r", "\0")):
        return None
    return f"{family} - {colour}", PARENTS[family], vendor


def installed_parents(root):
    system = root.parents[2] / "system"
    return {p.stem for p in system.rglob("*.json") if p.is_file()}


def select_parent(parent, available):
    if parent in available:
        return parent
    fallback = FALLBACKS.get(parent)
    if fallback in available:
        print(f"FALLBACK {parent}: unavailable; using {fallback}")
        return fallback
    return None


def updates(f, sync_nozzle=False, sync_bed=True):
    result = {}
    raw = f.get("color_hex")
    if raw:
        raw = str(raw).strip().lstrip("#").upper()
        if re.fullmatch(r"[0-9A-F]{6}([0-9A-F]{2})?", raw):
            result["default_filament_colour"] = ["#" + raw]
    bed_temp = f.get("settings_bed_temp")
    if sync_bed and bed_temp is not None and not isinstance(bed_temp, bool):
        try:
            temp = float(bed_temp)
            if 0 < temp <= 110:
                value = f"{temp:g}"
                result["textured_plate_temp"] = [value]
                result["textured_plate_temp_initial_layer"] = [value]
        except (TypeError, ValueError, OverflowError):
            pass
    if sync_nozzle:
        raw_temp = f.get("settings_extruder_temp")
        if raw_temp is not None and not isinstance(raw_temp, bool):
            try:
                temp = float(raw_temp)
                if 0 < temp <= 350:
                    result["nozzle_temperature"] = [f"{temp:g}"]
                    result["nozzle_temperature_initial_layer"] = [f"{temp:g}"]
            except (TypeError, ValueError, OverflowError):
                pass
    return result


def cost_update(f, spool):
    """Spool purchase price per kg, with filament definition price fallback."""
    sources = (
        (spool.get("price"), spool.get("initial_weight")),
        (f.get("price"), f.get("weight")),
    )
    for price, weight in sources:
        if price is None or weight is None:
            continue
        try:
            price, weight = float(price), float(weight)
            if not (0 <= price < float("inf") and 0 < weight < float("inf")):
                continue
            value = f"{price * 1000 / weight:.4f}".rstrip("0").rstrip(".")
            return {"filament_cost": [value]}
        except (TypeError, ValueError, OverflowError):
            continue
    return {}


def get_catalogue(url, endpoint="filament"):
    request = urllib.request.Request(
        url.rstrip("/") + "/api/v1/" + endpoint,
        headers={"Accept": "application/json", "User-Agent": "spoolman-orca-sync/1.0"}
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        data = json.load(response)
    if not isinstance(data, list):
        raise ValueError(f"Spoolman returned something other than a list for {endpoint}")
    return data


def config_home():
    raw = os.environ.get("XDG_CONFIG_HOME")
    return Path(raw) if raw and Path(raw).is_absolute() else Path.home() / ".config"


def default_config_path():
    return config_home() / "spoolsync" / "config.toml"


def load_config(path, required=False):
    """Missing default config is allowed for CLI-only use."""
    try:
        with path.open("rb") as stream:
            cfg = tomllib.load(stream)
    except FileNotFoundError:
        if required:
            raise ValueError(f"Configuration file not found: {path}")
        return {}
    schema = {
        "spoolman": {"url": str},
        "orca": {"installation": str, "user_uuid": str, "filament_dir": str},
        "sync": {"bed_temperature": bool, "nozzle_temperature": bool},
    }
    for section, values in cfg.items():
        if section not in schema or not isinstance(values, dict):
            raise ValueError(f"Unknown or invalid config section: {section}")
        for key, value in values.items():
            expected = schema[section].get(key)
            if expected is None or type(value) is not expected:
                raise ValueError(f"Unknown or invalid config option: {section}.{key}")
            if expected is str and not value.strip():
                raise ValueError(f"Empty config option: {section}.{key}")
    return cfg


def default_orca_dir(installation="auto", user_uuid=None):
    """Resolve one unambiguous existing Linux Orca user preset directory."""
    home = Path.home()
    roots = {
        "flatpak": home / ".var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer",
        "native": config_home() / "OrcaSlicer",
    }
    if installation not in ("auto", *roots):
        raise ValueError("orca.installation must be auto, flatpak or native")
    if user_uuid is not None and (
        not re.fullmatch(r"[A-Za-z0-9_-]+", user_uuid)
    ):
        raise ValueError("orca.user_uuid must be a single user directory name")
    candidates = []
    for kind, root in roots.items():
        if installation != "auto" and installation != kind:
            continue
        users = root / "user"
        if user_uuid is not None:
            paths = [users / user_uuid / "filament"]
        else:
            paths = sorted(users.glob("*/filament"))
        candidates.extend(path for path in paths if path.is_dir())
    if len(candidates) == 1:
        return candidates[0]
    hint = "Set [orca] installation and user_uuid in config.toml, or pass --orca-dir."
    if not candidates:
        raise ValueError(f"No OrcaSlicer user filament directory found. {hint}")
    raise ValueError("Multiple OrcaSlicer user filament directories found:\n  "
                     + "\n  ".join(map(str, candidates)) + "\n" + hint)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"spoolsync {VERSION}")
    parser.add_argument("--config", type=Path, help="Config file (default: $XDG_CONFIG_HOME/spoolsync/config.toml or ~/.config/spoolsync/config.toml)")
    parser.add_argument("--url", help="Spoolman base URL (overrides config)")
    parser.add_argument("--orca-dir", help="Orca user filament directory (overrides config and discovery)")
    parser.add_argument("--spool", action="append", default=[], metavar="PRESET=ID", help="Select physical spool for a named preset; repeatable")
    parser.add_argument("--sync-bed-temp", action=argparse.BooleanOptionalAction, default=None, help="Synchronize textured bed temperatures (default: enabled)")
    parser.add_argument("--sync-nozzle-temp", action=argparse.BooleanOptionalAction, default=None, help="Synchronize nozzle temperatures (default: disabled)")
    parser.add_argument("--sync", action="store_true", help="Apply proposed changes (default: dry-run)")
    parser.add_argument("--watch", type=int, metavar="SECONDS", help="Repeat every N seconds (minimum 60); requires --sync")
    args = parser.parse_args(argv)
    try:
        cfg = load_config((args.config or default_config_path()).expanduser(), required=args.config is not None)
        orca = cfg.get("orca", {})
        settings = cfg.get("sync", {})
        args.url = args.url or cfg.get("spoolman", {}).get("url")
        if not args.url:
            raise ValueError("Set [spoolman] url in config.toml or pass --url")
        if args.sync_bed_temp is None:
            args.sync_bed_temp = settings.get("bed_temperature", True)
        if args.sync_nozzle_temp is None:
            args.sync_nozzle_temp = settings.get("nozzle_temperature", False)
        directory = args.orca_dir or orca.get("filament_dir")
        if directory:
            args.orca_dir = str(Path(directory).expanduser().resolve())
        else:
            args.orca_dir = str(default_orca_dir(orca.get("installation", "auto"), orca.get("user_uuid")))
        if args.watch is not None and (args.watch < 60 or not args.sync):
            raise ValueError("--watch requires --sync and an interval of at least 60 seconds")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return args



def run(args):
    root = Path(args.orca_dir).expanduser()
    if not root.is_dir():
        raise ValueError(f"Orca filament directory not found: {root}")
    available = installed_parents(root)
    catalogue = get_catalogue(args.url)
    spools = get_catalogue(args.url, "spool")
    by_filament = {}
    spool_by_id = {}
    for spool in spools:
        if spool.get("archived"):
            continue
        spool_by_id[str(spool["id"])] = spool
        filament_id = (spool.get("filament") or {}).get("id")
        if filament_id is not None:
            by_filament.setdefault(filament_id, []).append(str(spool["id"]))
    overrides = {}
    for item in args.spool:
        if "=" not in item:
            raise ValueError("--spool expects 'Preset Name=Spool ID'")
        preset, sid = item.rsplit("=", 1)
        if not preset.strip() or not sid.strip().isdigit():
            raise ValueError(f"Invalid --spool value: {item!r}")
        overrides[preset.strip().casefold()] = sid.strip()
    grouped = {}
    for f in catalogue:
        resolved = resolve(f)
        if not resolved:
            print(f"SKIP unmapped filament #{f.get('id')}: {(f.get('vendor') or {}).get('name')} / {f.get('name')}")
            continue
        name, parent, vendor = resolved
        grouped.setdefault(name.casefold(), []).append((name, parent, vendor, f))
    planned = []
    for records in grouped.values():
        if len(records) > 1:
            coloured = [r for r in records if "default_filament_colour" in updates(r[3])]
            if len(coloured) == 1:
                ids = ", ".join(str(r[3].get("id")) for r in records)
                print(f"NOTE duplicate catalogue name {records[0][0]!r} (IDs {ids}): using sole coloured definition #{coloured[0][3].get('id')}")
                records = coloured
            else:
                ids = ", ".join(str(r[3].get("id")) for r in records)
                print(f"SKIP ambiguous duplicate catalogue name {records[0][0]!r}: filament IDs {ids}")
                continue
        name, parent, vendor, f = records[0]
        path = root / (name + ".json")
        candidates = by_filament.get(f.get("id"), [])
        chosen = overrides.get(name.casefold())
        if chosen is not None and chosen not in candidates:
            print(f"SKIP {name}: override spool #{chosen} is not an active spool of filament #{f.get('id')}")
            continue
        if not candidates:
            if path.exists():
                print(f"ARCHIVED {path.name}: no active physical spools. Delete this preset inside OrcaSlicer so cloud sync records the deletion; local file left untouched.")
            else:
                print(f"SKIP {name}: no active physical spools; no preset created.")
            continue
        preferred = parent
        parent = select_parent(preferred, available)
        if parent is None:
            print(f"SKIP {name}: required parent {preferred!r} not found in installed system presets")
            continue
        legacy_names = {
            "Bambu PETG Translucent - Clear": "Generic PETG - Clear",
            "Bambu PLA Translucent - Ice Blue": "Bambu PLA Basic - Translucent Ice Blue",
        }
        legacy = legacy_names.get(name)
        if legacy and (root / (legacy + ".json")).exists():
            print(f"NOTICE {name}: legacy preset {legacy!r} exists; review calibrations and delete it in OrcaSlicer after verifying the replacement")
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(old, dict):
                print(f"SKIP malformed preset: {path.name}")
                continue
            new = dict(old)
            new["compatible_printers"] = []
            new.update(updates(f, args.sync_nozzle_temp, args.sync_bed_temp))
            if old.get("inherits") != parent:
                if preferred == "Bambu PETG Matte @System" and old.get("inherits") in ("Generic PETG @System", FALLBACKS[preferred]):
                    new["inherits"] = parent
                elif preferred in FALLBACKS and old.get("inherits") == FALLBACKS[preferred]:
                    new["inherits"] = parent
                else:
                    print(f"NOTICE {name}: existing parent {old.get('inherits')!r} differs from {parent!r}; preserving custom inheritance")
            current = old.get("filament_notes") or []
            current_id = str(current[0]).strip() if isinstance(current, list) and current else ""
            if chosen is not None:
                selected_id = chosen
            elif current_id in candidates:
                selected_id = current_id
            elif len(candidates) == 1:
                selected_id = candidates[0]
                print(f"AUTO {name}: replacing missing/archived spool #{current_id or 'none'} with sole active spool #{selected_id}.")
            else:
                selected_id = None
                print(f"WARNING {name}: spool note {current_id!r} is missing/archived; active IDs: {', '.join(candidates)}. Use --spool '{name}=ID' to select.")
            if selected_id is not None and selected_id != current_id:
                new["filament_notes"] = [selected_id]
            if selected_id in candidates:
                new.update(cost_update(f, spool_by_id[selected_id]))
            else:
                print(f"INFO {name}: price unchanged until a valid physical spool is selected.")
            if new != old:
                changes = {k: (old.get(k), new[k]) for k in new if old.get(k) != new[k]}
                planned.append((path, new, False, changes))
        else:
            values = updates(f, args.sync_nozzle_temp, args.sync_bed_temp)
            if "default_filament_colour" not in values:
                print(f"SKIP new preset {name!r}: missing valid colour")
                continue
            if chosen is None:
                if len(candidates) == 1:
                    chosen = candidates[0]
                else:
                    print(f"SKIP new {name}: {'multiple' if candidates else 'no'} active physical spools ({', '.join(candidates) or 'none'}). Use --spool '{name}=ID' when a spool is loaded.")
                    continue
            values.update(cost_update(f, spool_by_id[chosen]))
            new = {
                "filament_notes": [chosen],
                "_comment": MARKER,
                "name": name, "filament_settings_id": [name],
                "inherits": parent, "from": "User",
                "compatible_printers": [],
                "filament_vendor": [vendor],
                "filament_type": ["PETG" if (f.get("material") or "").strip().upper() == "PETG" else "PLA"],
                "version": "2.4.0.3",
                **values,
            }
            planned.append((path, new, True, {"inherits": parent, "filament_notes": [chosen], **values}))
    if not planned:
        print("No changes necessary.")
        return
    for path, _, created, changes in planned:
        print(f"{'CREATE' if created else 'UPDATE'} {path.name}")
        for key, value in changes.items():
            if created:
                print(f"  {key}: {value!r}")
            else:
                print(f"  {key}: {value[0]!r} -> {value[1]!r}")
    print(f"\n{len(planned)} writes proposed. Mode: {'SYNC' if args.sync else 'DRY RUN'}")
    if not args.sync:
        return
    backup = root / ".spoolman-sync-backups" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup.mkdir(parents=True, exist_ok=False)
    for path, new, created, _ in planned:
        info = path.with_suffix(".info")
        if path.exists():
            shutil.copy2(path, backup / path.name)
        if info.exists():
            shutil.copy2(info, backup / info.name)
        temp = path.with_name(path.name + ".tmp")
        try:
            temp.write_text(json.dumps(new, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
            temp.replace(path)
            if created and not info.exists():
                info.write_text(INFO.format(timestamp=int(time.time())), encoding="utf-8")
        finally:
            temp.unlink(missing_ok=True)
    print(f"Applied {len(planned)} writes. Backups: {backup}")
    print("Restart OrcaSlicer to inspect the results.")


def main():
    args = parse_args()
    print(f"OrcaSlicer filament directory: {args.orca_dir}")
    while True:
        try:
            run(args)
        except (OSError, ValueError, json.JSONDecodeError, urllib.error.URLError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(args.watch)


if __name__ == "__main__":
    sys.exit(main())
