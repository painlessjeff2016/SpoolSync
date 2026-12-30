import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("spoolsync", Path(__file__).resolve().parents[1] / "spoolman_orca_sync.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class SpoolSyncTests(unittest.TestCase):
    def filament(self, name, material="PLA", vendor="Bambu Lab", **kw):
        return dict(name=name, material=material, vendor={"name": vendor}, **kw)

    def test_families(self):
        samples = [
            ("Glow Yellow", "PLA", "Bambu PLA Glow - Yellow", "Bambu PLA Glow @System"),
            ("Translucent Ice Blue", "PLA", "Bambu PLA Translucent - Ice Blue", "Bambu PLA Translucent @System"),
            ("Matte Caramel", "PLA", "Bambu PLA Matte - Caramel", "Bambu PLA Matte @System"),
            ("Silk+ Candy Red", "PLA", "Bambu PLA Silk+ - Candy Red", "Bambu PLA Silk+ @System"),
            ("Clear", "PETG", "Bambu PETG Translucent - Clear", "Bambu PETG Translucent @System"),
            ("Matte White", "PETG", "Bambu PETG Matte - White", "Bambu PETG Matte @System"),
        ]
        for name, mat, expected, parent in samples:
            with self.subTest(name=name):
                self.assertEqual(sync.resolve(self.filament(name, mat))[:2], (expected, parent))

    def test_unknown_pla_variant_not_basic(self):
        self.assertIsNone(sync.resolve(self.filament("Metal Copper")))

    def test_bed_and_optional_nozzle_temperatures(self):
        f = self.filament("Matte White", "PETG", settings_bed_temp=70, settings_extruder_temp=245)
        self.assertEqual(sync.updates(f)["textured_plate_temp"], ["70"])
        self.assertEqual(sync.updates(f)["textured_plate_temp_initial_layer"], ["70"])
        self.assertNotIn("nozzle_temperature", sync.updates(f))
        self.assertEqual(sync.updates(f, True)["nozzle_temperature"], ["245"])
        self.assertEqual(sync.updates(f, True)["nozzle_temperature_initial_layer"], ["245"])

    def test_spool_price_per_kg(self):
        self.assertEqual(sync.cost_update({}, {"price": 17.03, "initial_weight": 1000})["filament_cost"], ["17.03"])
        self.assertEqual(sync.cost_update({}, {"price": 0, "initial_weight": 1000})["filament_cost"], ["0"])

    def test_fallback_parent(self):
        self.assertEqual(sync.select_parent("Bambu PETG Matte @System", {"Bambu PETG Basic @System"}), "Bambu PETG Basic @System")
        self.assertIsNone(sync.select_parent("Bambu PLA Glow @System", set()))


if __name__ == "__main__":
    unittest.main()
