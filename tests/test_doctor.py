#!/usr/bin/env python3
"""Unit tests for antigravity_bootstrap.doctor (hermetic, zero network)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_bootstrap import doctor  # noqa: E402


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_credentials_permissions_never_reads_secret_value(self):
        cred = self.root / "credentials.json"
        secret_marker = "synthetic-app-secret-never-appear"
        cred.write_text(
            f'{{"username":"u","app_password":"{secret_marker}"}}', encoding="utf-8"
        )
        os.chmod(cred, 0o644)
        res_bad = doctor.check_credentials_file(cred)
        self.assertEqual(res_bad.status, "fail")
        self.assertNotIn(secret_marker, res_bad.detail)

        os.chmod(cred, 0o600)
        res_ok = doctor.check_credentials_file(cred)
        self.assertEqual(res_ok.status, "pass")
        self.assertNotIn(secret_marker, res_ok.detail)

    def test_check_gitlab_token_file_enforces_0600_and_never_reads_secret(self):
        tok = self.root / "gitlab-token"
        secret_marker = "synthetic-gitlab-pat-never-appear"
        tok.write_text(f"{secret_marker}\n", encoding="utf-8")
        os.chmod(tok, 0o644)
        res_bad = doctor.check_gitlab_token_file(tok)
        self.assertEqual(res_bad.status, "fail")
        self.assertNotIn(secret_marker, res_bad.detail)

        os.chmod(tok, 0o600)
        res_ok = doctor.check_gitlab_token_file(tok)
        self.assertEqual(res_ok.status, "pass")
        self.assertNotIn(secret_marker, res_ok.detail)

    def test_run_doctor_aggregates_cli_creds_and_endpoints(self):
        cred = self.root / "credentials.json"
        cred.write_text('{"username":"u"}', encoding="utf-8")
        os.chmod(cred, 0o600)

        def fake_runner(cmd, **_kwargs):
            if cmd[:3] == ["agy", "plugin", "list"]:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout='[{"name":"homelab","enabled":true}]', stderr=""
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="1.6.1\n", stderr="")

        def fake_probe(url: str, timeout: float = 5.0):
            _ = timeout
            if "nats" in url:
                return (True, "tls_ok")
            return (True, "http_200")

        report = doctor.run_doctor(
            credentials_path=cred,
            gitconfig_path=self.root / "gitconfig",
            gitlab_token_path=self.root / "gitlab-token",
            endpoints=(
                (
                    "mcp.example.com",
                    "https://mcp.example.com/.well-known/oauth-protected-resource",
                ),
                ("nats.example.com", "wss://nats.example.com"),
            ),
            runner=fake_runner,
            probe=fake_probe,
        )
        self.assertTrue(report.ok)
        names = [c.name for c in report.checks]
        self.assertIn("agy_plugins", names)
        self.assertIn("credentials_file", names)
        self.assertIn("gitlab_token_file", names)
        self.assertIn("endpoint:mcp.example.com", names)
        self.assertIn("endpoint:nats.example.com", names)

    def test_load_endpoints_parses_env_and_defaults_empty(self):
        self.assertEqual(doctor.load_endpoints(env={}), ())
        parsed = doctor.load_endpoints(
            env={
                "BOOTSTRAP_ENDPOINTS": (
                    "https://auth.example.com/health,nats=wss://nats.example.com"
                )
            }
        )
        self.assertEqual(
            parsed,
            (
                ("auth.example.com", "https://auth.example.com/health"),
                ("nats", "wss://nats.example.com"),
            ),
        )


if __name__ == "__main__":
    unittest.main()
