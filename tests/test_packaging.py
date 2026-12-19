"""Packaging and distribution asset tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aria_x
from aria_x import cli

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_manifest_includes_launcher_and_japanese_readme(self) -> None:
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        tokens = set(manifest.split())
        self.assertIn("aria-x", tokens)
        self.assertIn("README.ja.md", tokens)

    def test_packaged_demo_target_matches_example(self) -> None:
        packaged = Path(aria_x.__file__).resolve().parent / "demo_target.py"
        example = ROOT / "examples" / "demo_target.py"
        self.assertTrue(packaged.is_file(), f"missing packaged demo_target: {packaged}")
        self.assertEqual(packaged.read_text(encoding="utf-8"),
                         example.read_text(encoding="utf-8"))

    def test_resolve_demo_target_falls_back_to_packaged_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_cli = Path(tmp) / "site-packages" / "aria_x" / "cli.py"
            fake_cli.parent.mkdir(parents=True)
            fake_pkg_target = fake_cli.parent / "demo_target.py"
            fake_pkg_target.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            with mock.patch.object(cli, "__file__", str(fake_cli)):
                script, checkout = cli._resolve_demo_target()
            self.assertEqual(script, fake_pkg_target.resolve())
            self.assertIsNone(checkout)


# ---------------------------------------------------------------------------
# v0.5.0: cross-document consistency. Two release processes missed document
# drift by hand (27 -> 28 tools, 373 -> 374 tests); these tests make every
# duplicated count self-checking so a forgotten doc bump fails CI instead
# of a review round.
# ---------------------------------------------------------------------------


class PackagingConsistencyTests(unittest.TestCase):
    def _read(self, name: str) -> str:
        return (ROOT / name).read_text(encoding="utf-8")

    def _discover_count(self) -> int:
        loader = unittest.TestLoader()
        suite = loader.discover(str(ROOT / "tests"))
        return suite.countTestCases()

    def test_readme_badge_test_count_matches_discovery(self):
        import re
        count = self._discover_count()
        for readme in ("README.md", "README.en.md"):
            match = re.search(r"tests-(\d+)%20passing", self._read(readme))
            self.assertIsNotNone(match, f"missing tests badge in {readme}")
            self.assertEqual(int(match.group(1)), count,
                             f"{readme} badge is stale (badge={match.group(1)}, actual={count})")

    def test_readme_prose_test_counts_match_discovery(self):
        count = self._discover_count()
        zh = self._read("README.md")
        en = self._read("README.en.md")
        self.assertIn(f"运行全部 {count} 个单元测试", zh)
        self.assertIn(f"# {count} 个单元与集成测试", zh)
        self.assertIn(f"runs all {count} unit tests", en)
        self.assertIn(f"# {count} unit and integration tests", en)

    def test_version_is_consistent_everywhere(self):
        import re
        from aria_x import __version__
        self.assertTrue(__version__[0].isdigit())
        self.assertIn(f'version = "{__version__}"', self._read("pyproject.toml"))
        self.assertIn(f'version: "{__version__}"', self._read("CITATION.cff"))
        for readme in ("README.md", "README.en.md", "README.ja.md"):
            text = self._read(readme)
            self.assertIn(f"version-v{__version__}-orange", text,
                          f"{readme} version badge is stale")
            self.assertIn(f"ARIA-X v{__version__} · AGPL-3.0-or-later", text,
                          f"{readme} footer version is stale")

    def test_tool_catalog_count_matches_registry(self):
        import re
        from aria_x.tools.builtin import TOOL_NAMES
        tools_doc = self._read("docs/TOOLS.md")
        match = re.search(r"## 总表（(\d+) 个）", tools_doc)
        self.assertIsNotNone(match, "TOOLS.md summary table header missing")
        self.assertEqual(int(match.group(1)), len(TOOL_NAMES),
                         f"TOOLS.md says {match.group(1)} tools, registry has {len(TOOL_NAMES)}")
        zh = self._read("README.md")
        self.assertIn(f"## 内置工具目录（{len(TOOL_NAMES)} 个）", zh)
        self.assertIn(f"{len(TOOL_NAMES)} 个内置工具", zh)
        en = self._read("README.en.md")
        self.assertIn(f"## Built-in Tool Catalog ({len(TOOL_NAMES)} Tools)", en)
        self.assertIn(f"{len(TOOL_NAMES)} built-in tools", en)
        ja = self._read("README.ja.md")
        self.assertIn(f"{len(TOOL_NAMES)} 種類の内蔵ツール", ja)

    def test_checksum_manifest_covers_tracked_files(self):
        """Anything tracked but missing from SHA256SUMS.txt is exactly the
        v0.4.0-class miss (manifest regenerated before staging). Parsed as an
        exact path set — a substring check could be satisfied by unrelated
        longer paths. No exemption: CI workflow files are part of the tree.
        """
        import subprocess
        if not (ROOT / ".git").exists():
            self.skipTest("not a git checkout (sdist run)")
        manifest = self._read("SHA256SUMS.txt")
        hashed = {line.split()[1][2:] for line in manifest.splitlines()
                  if line.strip() and line.split()[1].startswith("./")}
        tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                                 text=True, check=True).stdout.split()
        missing = [f for f in tracked if f != "SHA256SUMS.txt" and f not in hashed]
        self.assertEqual(missing, [], f"files missing from SHA256SUMS.txt: {missing}")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
