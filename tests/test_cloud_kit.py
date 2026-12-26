#!/usr/bin/env python3
"""Unit tests for antigravity_bootstrap.cloud_kit."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_bootstrap import cloud_kit  # noqa: E402


class CloudKitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "cloud-kit"

    def tearDown(self):
        self.tmp.cleanup()

    def test_generate_cloud_kit_creates_valid_skill_zip_and_env(self):
        artifacts = cloud_kit.generate_cloud_kit(self.out)
        skill_md = self.out / "skills" / "homelab-cloud-ops" / "SKILL.md"
        skill_zip = self.out / "homelab-cloud-ops.zip"
        env_json = self.out / "environment.json"
        setup_md = self.out / "CLOUD-SETUP.md"

        self.assertTrue(skill_md.is_file())
        self.assertTrue(skill_zip.is_file())
        self.assertTrue(env_json.is_file())
        self.assertTrue(setup_md.is_file())
        self.assertIn("skill_zip", artifacts)

        # Remote Agents personal skill upload limits: <= 2 MiB, <= 24 KB SKILL.md
        self.assertLess(skill_zip.stat().st_size, 2 * 1024 * 1024)
        skill_text = skill_md.read_text(encoding="utf-8")
        self.assertLess(len(skill_text.encode("utf-8")), 24000)
        self.assertIn("name: homelab-cloud-ops", skill_text)

        with zipfile.ZipFile(skill_zip, "r") as zf:
            names = zf.namelist()
            self.assertIn("homelab-cloud-ops/SKILL.md", names)

        env_data = json.loads(env_json.read_text(encoding="utf-8"))
        self.assertIn("install", env_data)

        setup_text = setup_md.read_text(encoding="utf-8")
        self.assertIn("agy remote-control start", setup_text)
        self.assertIn("Network secrets", setup_text)
        self.assertIn("dedicated", setup_text.lower())
        self.assertIn("30 days", setup_text.lower())
        self.assertIn("never", setup_text.lower())
        self.assertNotIn("\u2014", setup_text)


if __name__ == "__main__":
    unittest.main()
