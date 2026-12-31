"""Checks for the portable source tree, pinned dependencies and Windows release packaging."""

from importlib import metadata
from pathlib import Path
import sys
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config as project_config
import launcher_common


class PortableConfigurationTests(unittest.TestCase):
    def test_config_version_is_a_literal_for_inline_requirements(self):
        self.assertEqual(project_config.version, "0.1.0")
        self.assertEqual(project_config.config["version"], project_config.version)
        source = (ROOT / "config.py").read_text(encoding="utf-8")
        self.assertIn('version = "0.1.0"', source)

    def test_launcher_component_detects_game_beside_client(self):
        game_root = Path("C:/ExampleGames/HT")
        client = (
            game_root
            / "Client"
            / "WindowsNoEditor"
            / "Hotta"
            / "Binaries"
            / "Win64"
            / "QRSL.exe"
        )
        launcher = (game_root / "gameLauncher.exe").resolve()

        def fake_is_file(path):
            return path.resolve() == launcher

        with mock.patch.object(Path, "is_file", fake_is_file):
            self.assertEqual(
                project_config.find_game_launcher(str(client)),
                str(launcher),
            )

    def test_runtime_sources_do_not_hardcode_a_machine_specific_game_directory(self):
        runtime_sources = (
            "config.py",
            "launcher_common.py",
            "start_gui.py",
            "start_mcp.py",
        )
        for relative in runtime_sources:
            text = (ROOT / relative).read_text(encoding="utf-8")
            for marker in ("E:\\Game Program Files", "E:/Game Program Files", "C:\\Users"):
                self.assertNotIn(marker, text, f"{relative} contains local path {marker!r}")


class DependencyAndPackagingTests(unittest.TestCase):
    def test_requirements_are_fully_pinned_and_match_this_tested_environment(self):
        requirements = ROOT / "requirements.txt"
        pins = []
        for raw in requirements.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            self.assertIn("==", line, f"unpinned requirement: {line!r}")
            name, version = line.split("==", 1)
            self.assertTrue(name and version)
            self.assertEqual(metadata.version(name), version, f"installed version differs for {name}")
            pins.append(name.lower())
        self.assertEqual(len(pins), len(set(pins)), "duplicate requirement entries")
        # These two lines are removed by inline_ok_requirements; all their
        # transitive dependencies must remain pinned in the flattened file.
        self.assertIn("ok-script", pins)
        self.assertIn("pyappify", pins)

    def test_deploy_manifest_contains_only_runtime_requirements(self):
        entries = []
        for raw in (ROOT / "deploy.txt").read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                entries.append(line)
        self.assertEqual(
            set(entries),
            {
                "assets",
                "tasks",
                "config.py",
                "launcher_common.py",
                "start_gui.py",
                "requirements.txt",
                "pyappify.yml",
                "README.md",
                "CHANGELOG.md",
                "LICENSE",
            },
        )
        for entry in entries:
            self.assertTrue((ROOT / entry).exists(), f"missing deploy entry: {entry}")

    def test_pyappify_profile_is_portable_and_requests_admin_gui(self):
        text = (ROOT / "pyappify.yml").read_text(encoding="utf-8")
        for expected in (
            'name: "ok-ht"',
            "uac: true",
            'name: "release"',
            'git_url: "https://github.com/201917221/ok-ht.git"',
            'main_script: "start_gui.py"',
            'requires_python: "3.12"',
            'requirements: "requirements.txt"',
            "admin: true",
            "use_pythonw: true",
            'pip_args: "--no-deps"',
        ):
            self.assertIn(expected, text)

    def test_release_workflow_pins_action_runs_tests_and_checks_packaged_configs(self):
        workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        self.assertIn('tags:\n      - "v*"', workflow.replace("\r\n", "\n"))
        self.assertIn("python -m unittest discover -s tests -p \"test_*.py\" -v", workflow)
        self.assertIn("python tools/check_templates.py", workflow)
        self.assertIn("python -m ok.update.inline_ok_requirements", workflow)
        self.assertIn("__REPOSITORY_URL__", workflow)
        self.assertIn('$_.Name -eq "app.json"', workflow)
        self.assertIn('$_.Name -eq "pyappify.yml"', workflow)
        self.assertRegex(workflow, r"ok-oldking/pyappify-action@[0-9a-f]{40}")
        self.assertIn("softprops/action-gh-release@v2", workflow)
        self.assertIn("files: pyappify_dist/*", workflow)
        self.assertIn("body_path: pyappify_release_notes.md", workflow)

    def test_gitignore_excludes_private_runtime_data_and_generated_directories(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for expected in (
            "/.venv/",
            "/logs/",
            "/screenshots/",
            "/configs/",
            "/.agents/",
            "/ok/",
            "/pyappify/",
            "*.lnk",
        ):
            self.assertIn(expected, ignore)
        # Authoring material and tests are source, not excludes.
        self.assertNotIn("ok_templates", ignore)
        self.assertNotIn("tests/fixtures", ignore)


if __name__ == "__main__":
    unittest.main()
