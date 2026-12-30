import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_sync import sync


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "xdg")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.home_patch = patch.object(sync.Path, "home", return_value=self.home)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)

    def profile(self, kind, user):
        base = (self.home / "xdg/OrcaSlicer" if kind == "native" else
                self.home / ".var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer")
        path = base / "user" / user / "filament"
        path.mkdir(parents=True)
        return path

    def config(self, content):
        path = sync.default_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_unique_native_or_flatpak_discovery(self):
        self.assertEqual(sync.default_config_path(), self.home / "xdg/spoolsync/config.toml")
        path = self.profile("flatpak", "default")
        self.assertEqual(sync.default_orca_dir(), path)

    def test_ambiguous_profiles_require_choice(self):
        native = self.profile("native", "default")
        flatpak = self.profile("flatpak", "test-user")
        with self.assertRaisesRegex(ValueError, "Multiple"):
            sync.default_orca_dir()
        self.assertEqual(sync.default_orca_dir("native"), native)
        self.assertEqual(sync.default_orca_dir("auto", "test-user"), flatpak)

    def test_config_only_dry_run_and_temperature_flags(self):
        root = self.profile("native", "test-user")
        self.config('[spoolman]\nurl = "http://example.invalid:7912"\n[orca]\ninstallation = "native"\nuser_uuid = "test-user"\n[sync]\nbed_temperature = false\nnozzle_temperature = true\n')
        args = sync.parse_args([])
        self.assertEqual(args.orca_dir, str(root))
        self.assertEqual(args.url, "http://example.invalid:7912")
        self.assertFalse(args.sync)
        self.assertFalse(args.sync_bed_temp)
        self.assertTrue(args.sync_nozzle_temp)
        values = sync.updates({"settings_bed_temp": 70, "settings_extruder_temp": 245},
                              args.sync_nozzle_temp, args.sync_bed_temp)
        self.assertNotIn("textured_plate_temp", values)
        self.assertEqual(values["nozzle_temperature"], ["245"])

    def test_cli_overrides_config(self):
        root = self.profile("flatpak", "another")
        self.config('[spoolman]\nurl = "http://old.invalid"\n[orca]\ninstallation = "native"\n[sync]\nnozzle_temperature = true\nbed_temperature = false\n')
        args = sync.parse_args(["--url", "http://new.invalid", "--orca-dir", str(root),
                                "--no-sync-nozzle-temp", "--sync-bed-temp"])
        self.assertEqual(args.url, "http://new.invalid")
        self.assertEqual(args.orca_dir, str(root))
        self.assertFalse(args.sync_nozzle_temp)
        self.assertTrue(args.sync_bed_temp)

    def test_explicit_config_file_and_directory(self):
        root = self.profile("native", "default")
        path = self.home / "other.toml"
        path.write_text('[spoolman]\nurl = "http://example.invalid"\n[orca]\nfilament_dir = "' + str(root) + '"\n')
        self.assertEqual(sync.parse_args(["--config", str(path)]).orca_dir, str(root))

    def test_legacy_cli_without_config(self):
        root = self.profile("native", "default")
        args = sync.parse_args(["--url", "http://example.invalid", "--orca-dir", str(root)])
        self.assertEqual(args.orca_dir, str(root))
        self.assertTrue(args.sync_bed_temp)
        self.assertFalse(args.sync_nozzle_temp)

    def test_invalid_config_rejected(self):
        for contents in ('[sync]\nnozzle_temperature = "yes"\n',
                         '[sync]\nsync = true\n',
                         '[orca\n'):
            with self.subTest(contents=contents):
                self.config(contents)
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    sync.parse_args([])

    def test_missing_explicit_config_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            sync.parse_args(["--config", str(self.home / "absent.toml")])

    def test_no_profile_or_invalid_user_rejected(self):
        with self.assertRaisesRegex(ValueError, "No OrcaSlicer"):
            sync.default_orca_dir()
        with self.assertRaisesRegex(ValueError, "single user"):
            sync.default_orca_dir("native", "../other")

    def test_config_cannot_enable_writes_and_watch_requires_sync(self):
        self.profile("native", "default")
        self.config('[spoolman]\nurl = "http://example.invalid"\n')
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            sync.parse_args(["--watch", "60"])

    def test_configured_dry_run_and_apply(self):
        root = self.profile("native", "default")
        system = root.parents[2] / "system/OrcaFilamentLibrary/filament/Bambu"
        system.mkdir(parents=True)
        (system / "Bambu PETG Translucent @System.json").write_text("{}")
        self.config('[spoolman]\nurl = "http://example.invalid"\n')
        f = {"id": 1, "name": "Clear", "material": "PETG",
             "vendor": {"name": "Bambu Lab"}, "color_hex": "FFFFFF",
             "settings_bed_temp": 70}
        spool = {"id": 8, "filament": {"id": 1}, "price": 20, "initial_weight": 1000}
        def catalogue(url, endpoint="filament"):
            return [f] if endpoint == "filament" else [spool]
        with patch.object(sync, "get_catalogue", side_effect=catalogue), contextlib.redirect_stdout(io.StringIO()):
            sync.run(sync.parse_args([]))
            self.assertFalse(list(root.iterdir()))
            sync.run(sync.parse_args(["--sync"]))
        import json
        profile = json.loads((root / "Bambu PETG Translucent - Clear.json").read_text())
        self.assertEqual(profile["filament_notes"], ["8"])
        self.assertEqual(profile["textured_plate_temp"], ["70"])
        self.assertEqual(profile["filament_cost"], ["20"])
