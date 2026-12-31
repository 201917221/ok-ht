"""Config must expose the ok-script built-in GUI features requested by the user."""

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import config


class BuiltinFeaturesConfigTests(unittest.TestCase):
    def test_interaction_dropdown_lists_all_methods_with_pynput_default(self):
        interaction = config["windows"]["interaction"]
        self.assertIsInstance(interaction, list)
        self.assertEqual(interaction[0], "Pynput")
        for name in ("Genshin", "PostMessage", "ForegroundPostMessage", "PyDirect"):
            self.assertIn(name, interaction)

    def test_trigger_and_diagnosis_tasks_are_registered(self):
        self.assertIn(["tasks.support_tasks", "SupportHeartbeatTask"], config["trigger_tasks"])
        self.assertIn(["ok.task.DiagnosisTask", "DiagnosisTask"], config["onetime_tasks"])
        # WorldBossTask stays the first onetime task so it keeps priority.
        self.assertEqual(config["onetime_tasks"][0], ["tasks.world_boss", "WorldBossTask"])

    def test_plugin_and_overlay_are_enabled_and_adb_ocr_stay_off_until_installed(self):
        self.assertTrue(config["plugin"])
        self.assertTrue(config["use_overlay"])
        # adb/ocr must stay disabled until their extras are installed: ok-script's
        # device refresh imports adbutils inside the try-block that also performs
        # the PC window scan, so a missing module stops the GUI from finding the
        # game window entirely.
        self.assertNotIn("adb", config)
        self.assertNotIn("ocr", config)


if __name__ == "__main__":
    unittest.main()
