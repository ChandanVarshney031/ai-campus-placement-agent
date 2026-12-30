"""Tests verifying cross-platform VS Code workspace configuration (#3399)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
VSCODE_DIR = REPO_ROOT / ".vscode"

PERSONAL_OR_OS_SPECIFIC_PATTERNS = (
    re.compile(r"(^|[^a-zA-Z0-9])/home/"),
    re.compile(r"(^|[^a-zA-Z0-9])/Users/"),
    re.compile(r"[A-Za-z]:\\\\"),
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"Scripts[/\\\\]python\.exe", re.IGNORECASE),
    re.compile(r"/bin/python\d*"),
)

FORBIDDEN_ENV_KEYS = {
    "FLASK_SECRET_KEY",
    "ADMIN_SECRET_KEY",
    "GEMINI_API_KEY",
    "SECRET_KEY",
    "API_KEY",
    "DATABASE_URL",
}


def _iter_strings(value: object):
    """Yield every nested string inside parsed JSON values."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)
    elif isinstance(value, dict):
        for k, v in value.items():
            if isinstance(k, str):
                yield k
            yield from _iter_strings(v)


class VSCodeWorkspaceConfigTests(unittest.TestCase):
    """Verify .vscode recommendations, settings, launch configs, and CONTRIBUTING docs."""

    def test_expected_vscode_files_exist_and_are_tracked_in_gitignore(self) -> None:
        for filename in ("extensions.json", "settings.json", "launch.json"):
            path = VSCODE_DIR / filename
            self.assertTrue(path.is_file(), f"Missing {path}")
            json.loads(path.read_text(encoding="utf-8"))

        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for filename in ("extensions.json", "settings.json", "launch.json"):
            self.assertIn(f"!.vscode/{filename}", gitignore)

    def test_recommended_extensions_include_python_debugger_and_linters(self) -> None:
        data = json.loads((VSCODE_DIR / "extensions.json").read_text(encoding="utf-8"))
        recs = data.get("recommendations", [])
        self.assertIsInstance(recs, list)
        for ext in ("ms-python.python", "ms-python.debugpy", "ms-python.vscode-pylance"):
            self.assertIn(ext, recs)

    def test_settings_configure_cross_platform_interpreter_and_pytest(self) -> None:
        settings = json.loads((VSCODE_DIR / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings.get("python.venvPath"), "${workspaceFolder}")
        self.assertIn(".venv", settings.get("python.venvFolders", []))
        self.assertTrue(settings.get("python.terminal.activateEnvironment"))
        self.assertEqual(settings.get("python.envFile"), "${workspaceFolder}/.env")
        self.assertTrue(settings.get("python.testing.pytestEnabled"))
        self.assertFalse(settings.get("python.testing.unittestEnabled"))
        pytest_args = settings.get("python.testing.pytestArgs", [])
        self.assertIn("tests", pytest_args)
        self.assertIn("--no-cov", pytest_args)

    def test_launch_configs_cover_flask_and_pytest(self) -> None:
        launch = json.loads((VSCODE_DIR / "launch.json").read_text(encoding="utf-8"))
        configs = launch.get("configurations", [])
        self.assertGreaterEqual(len(configs), 2)

        modules = {cfg.get("module"): cfg for cfg in configs}
        self.assertIn("flask", modules)
        flask_cfg = modules["flask"]
        self.assertEqual(flask_cfg.get("type"), "debugpy")
        self.assertEqual(flask_cfg.get("request"), "launch")
        self.assertEqual(flask_cfg.get("cwd"), "${workspaceFolder}")
        self.assertEqual(flask_cfg.get("envFile"), "${workspaceFolder}/.env")
        self.assertEqual(flask_cfg.get("env", {}).get("FLASK_APP"), "app:app")

        pytest_cfgs = [cfg for cfg in configs if cfg.get("module") == "pytest"]
        self.assertGreaterEqual(len(pytest_cfgs), 1)
        for pcfg in pytest_cfgs:
            self.assertEqual(pcfg.get("type"), "debugpy")
            self.assertEqual(pcfg.get("cwd"), "${workspaceFolder}")
            self.assertEqual(pcfg.get("envFile"), "${workspaceFolder}/.env")

    def test_no_personal_paths_os_locked_python_or_secrets(self) -> None:
        for filename in ("extensions.json", "settings.json", "launch.json"):
            payload = json.loads((VSCODE_DIR / filename).read_text(encoding="utf-8"))
            for text in _iter_strings(payload):
                for pat in PERSONAL_OR_OS_SPECIFIC_PATTERNS:
                    self.assertIsNone(
                        pat.search(text),
                        f"OS-specific or personal path matched in {filename}: {text!r}",
                    )
            if isinstance(payload, dict) and "configurations" in payload:
                for cfg in payload["configurations"]:
                    env = cfg.get("env", {})
                    for key in env:
                        self.assertNotIn(
                            key.upper(),
                            FORBIDDEN_ENV_KEYS,
                            f"Secret env var '{key}' must come from .env, not launch.json",
                        )

    def test_contributing_md_documents_vscode_usage(self) -> None:
        doc = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("### VS Code Setup", doc)
        self.assertIn(".vscode/extensions.json", doc)
        self.assertIn(".vscode/settings.json", doc)
        self.assertIn(".vscode/launch.json", doc)
        self.assertIn("Windows", doc)
        self.assertIn("macOS", doc)
        self.assertIn("Linux", doc)


if __name__ == "__main__":
    unittest.main()
