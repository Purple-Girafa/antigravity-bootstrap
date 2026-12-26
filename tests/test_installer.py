#!/usr/bin/env python3
"""Unit tests for antigravity_bootstrap.installer (hermetic, zero network)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_bootstrap import installer  # noqa: E402


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_credentials_file_sets_0600_and_validates_host(self):
        cred_path = self.root / "conf" / "credentials.json"
        # Empty allowlist fails closed for any remote HTTPS host.
        with self.assertRaises(ValueError):
            installer.write_credentials_file(
                cred_path,
                username="test-agent",
                app_password="synthetic-app-secret-for-test-only",
                token_url="https://auth.example.com/application/o/token/",
            )

        allowed = frozenset({"auth.example.com"})
        installer.write_credentials_file(
            cred_path,
            username="test-agent",
            app_password="synthetic-app-secret-for-test-only",
            token_url="https://auth.example.com/application/o/token/",
            allowed_hosts=allowed,
        )
        self.assertTrue(cred_path.is_file())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(cred_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(cred_path.parent.stat().st_mode), 0o700)
        data = json.loads(cred_path.read_text(encoding="utf-8"))
        self.assertEqual(data["username"], "test-agent")
        self.assertEqual(data["app_password"], "synthetic-app-secret-for-test-only")

        with self.assertRaises(ValueError):
            installer.write_credentials_file(
                cred_path,
                username="test-agent",
                app_password="synthetic-app-secret-for-test-only",
                token_url="https://evil.example/application/o/token/",
                allowed_hosts=allowed,
            )

    def test_write_standalone_gitconfig_creates_0700_helper_and_config(self):
        cfg_dir = self.root / "gitcfg"
        git_allowed = frozenset({"git.example.com"})
        cfg_path, helper_path = installer.write_standalone_gitconfig(
            cfg_dir,
            gitlab_user="test-agent",
            git_name="Test Agent",
            git_email="test-agent@example.com",
            gitlab_url="https://git.example.com",
            allowed_hosts=git_allowed,
        )
        self.assertTrue(cfg_path.is_file())
        self.assertTrue(helper_path.is_file())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(helper_path.stat().st_mode), 0o700)
        cfg_text = cfg_path.read_text(encoding="utf-8")
        self.assertIn(
            '[credential "https://git.example.com"]\n'
            "\thelper =\n"
            f"\thelper = {helper_path}\n",
            cfg_text,
        )
        self.assertNotIn(".claude", cfg_text)
        self.assertNotIn(
            "ANTIGRAVITY_GITLAB_TOKEN_FILE", helper_path.read_text(encoding="utf-8")
        )

        # Reject unsafe characters in git identity fields
        with self.assertRaises(ValueError):
            installer.write_standalone_gitconfig(
                cfg_dir,
                gitlab_user='bad"$(whoami)',
                git_name="Test",
                git_email="t@example.com",
                gitlab_url="https://git.example.com",
                allowed_hosts=git_allowed,
            )

    def test_write_secret_file_0600_from_open_under_umask_0_and_creates_bak_on_change(
        self,
    ):
        cred_path = self.root / "conf2" / "credentials.json"
        allowed = frozenset({"auth.example.com"})
        old_umask = os.umask(0)
        try:
            installer.write_credentials_file(
                cred_path,
                username="test-agent",
                app_password="synthetic-first-value-001",
                token_url="https://auth.example.com/application/o/token/",
                allowed_hosts=allowed,
            )
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(cred_path.stat().st_mode), 0o600)

            installer.write_credentials_file(
                cred_path,
                username="test-agent",
                app_password="synthetic-second-value-002",
                token_url="https://auth.example.com/application/o/token/",
                allowed_hosts=allowed,
            )
            bak = cred_path.with_name(cred_path.name + ".bak")
            self.assertTrue(bak.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(bak.stat().st_mode), 0o600)
            self.assertIn("synthetic-first-value-001", bak.read_text(encoding="utf-8"))
        finally:
            os.umask(old_umask)

    def test_sync_skills_preserves_unrelated_symlink(self):
        src = self.root / "src_skills2"
        other = self.root / "other_skill"
        dst = self.root / "dst_skills2"
        src.mkdir()
        other.mkdir()
        dst.mkdir()
        (src / "my-skill").mkdir()
        (src / "my-skill" / "SKILL.md").write_text(
            "---\nname: my-skill\n---\n", encoding="utf-8"
        )
        (dst / "my-skill").symlink_to(other)

        res = installer.sync_skills(src, dst)
        self.assertEqual(res.linked, [])
        self.assertEqual(res.skipped, ["my-skill"])
        self.assertEqual((dst / "my-skill").resolve(), other.resolve())

    def test_install_plugins_rejects_unallowed_repo_host_and_dash_ref_and_bad_origin(
        self,
    ):
        bad_host_manifest = {
            "schema_version": 1,
            "plugins": [
                {
                    "name": "evil",
                    "repo": "https://evil.example/a/b.git",
                    "ref": "main",
                    "profiles": ["agent"],
                    "status": "active",
                }
            ],
        }
        with self.assertRaises(ValueError):
            installer.install_plugins(
                bad_host_manifest,
                profile="agent",
                repos_dir=self.root / "repos_bad_host",
                runner=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, "", ""),
            )

        bad_ref_manifest = {
            "schema_version": 1,
            "plugins": [
                {
                    "name": "homelab",
                    "repo": "https://github.com/Purple-Girafa/antigravity-tools.git",
                    "ref": "--upload-pack=evil",
                    "profiles": ["agent"],
                    "status": "active",
                }
            ],
        }
        with self.assertRaises(ValueError):
            installer.install_plugins(
                bad_ref_manifest,
                profile="agent",
                repos_dir=self.root / "repos_bad_ref",
                runner=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, "", ""),
            )

        existing = self.root / "repos_origin" / "homelab"
        (existing / ".git").mkdir(parents=True)
        origin_manifest = {
            "schema_version": 1,
            "plugins": [
                {
                    "name": "homelab",
                    "repo": "https://github.com/Purple-Girafa/antigravity-tools.git",
                    "ref": "main",
                    "profiles": ["agent"],
                    "status": "active",
                }
            ],
        }

        def bad_origin_runner(cmd, **_kw):
            if "get-url" in cmd:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="https://other.example/wrong.git\n", stderr=""
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with self.assertRaises(installer.BootstrapError) as ctx:
            installer.install_plugins(
                origin_manifest,
                profile="agent",
                repos_dir=self.root / "repos_origin",
                runner=bad_origin_runner,
            )
        self.assertIn("origin", str(ctx.exception))

    def test_write_loop_temp_unlink_name_email_and_sha_guards(self):
        import unittest.mock as mock

        # 1. Partial os.write loop writes entire payload intact
        target = self.root / "loop" / "secret.txt"
        real_write = os.write

        def short_write(fd, data):
            chunk = bytes(data)[:3]
            return real_write(fd, chunk)

        with mock.patch(
            "antigravity_bootstrap.installer.os.write", side_effect=short_write
        ):
            installer.write_gitlab_token_file(
                target, token="synthetic-long-token-value"
            )
        self.assertEqual(
            target.read_text(encoding="utf-8").strip(), "synthetic-long-token-value"
        )

        # 2. Failed os.write unlinks temp file leaving zero .tmp artifacts behind
        fail_dir = self.root / "fail_write"
        with mock.patch(
            "antigravity_bootstrap.installer.os.write", side_effect=OSError("disk full")
        ):
            with self.assertRaises(OSError):
                installer.write_gitlab_token_file(fail_dir / "tok", token="synthetic-x")
        leftovers = list(fail_dir.glob("*.tmp.*"))
        self.assertEqual(leftovers, [])

        # 3. Name and email validation reject newlines/metacharacters
        git_allowed = frozenset({"git.example.com"})
        with self.assertRaises(ValueError):
            installer.write_standalone_gitconfig(
                self.root / "g1",
                gitlab_user="valid-user",
                git_name="Bad\nName",
                git_email="ok@example.com",
                gitlab_url="https://git.example.com",
                allowed_hosts=git_allowed,
            )
        with self.assertRaises(ValueError):
            installer.write_standalone_gitconfig(
                self.root / "g2",
                gitlab_user="valid-user",
                git_name="Good Name",
                git_email="not-an-email",
                gitlab_url="https://git.example.com",
                allowed_hosts=git_allowed,
            )

        # 4. Invalid commit_sha format and mismatched HEAD SHA
        with self.assertRaises(ValueError):
            installer._ensure_repo_checkout(
                "https://github.com/Purple-Girafa/example.git",
                "main",
                self.root / "bad_sha_fmt",
                runner=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, "", ""),
                commit_sha="not-hex-sha!",
            )

        def mismatch_runner(cmd, **_kw):
            if "rev-parse" in cmd:
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout="1111111111111111111111111111111111111111\n",
                    stderr="",
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with self.assertRaises(installer.BootstrapError) as ctx:
            installer._ensure_repo_checkout(
                "https://github.com/Purple-Girafa/example.git",
                "main",
                self.root / "bad_sha_val",
                runner=mismatch_runner,
                commit_sha="2222222222222222222222222222222222222222",
            )
        self.assertIn("sha_mismatch", str(ctx.exception))

    def test_real_git_checkout_pins_sha_across_clone_and_rerun_when_main_moves(self):
        import shutil
        import unittest.mock as mock

        if shutil.which("git") is None:
            self.skipTest("git binary not available in container")

        origin = self.root / "origin_repo"
        origin.mkdir()
        git_env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        subprocess.run(
            ["git", "init", "-b", "main", str(origin)], check=True, capture_output=True
        )
        (origin / "f.txt").write_text("v1\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(origin), "add", "f.txt"], check=True, env=git_env
        )
        subprocess.run(
            ["git", "-C", str(origin), "commit", "-m", "c1"],
            check=True,
            env=git_env,
            capture_output=True,
        )
        sha1 = subprocess.run(
            ["git", "-C", str(origin), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        # Advance main to a newer commit sha2
        (origin / "f.txt").write_text("v2\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(origin), "add", "f.txt"], check=True, env=git_env
        )
        subprocess.run(
            ["git", "-C", str(origin), "commit", "-m", "c2"],
            check=True,
            env=git_env,
            capture_output=True,
        )

        dest = self.root / "checked_out"
        with mock.patch("antigravity_bootstrap.installer.validate_https_host"):
            # Fresh clone pinned to sha1 even though main is at sha2
            installer._ensure_repo_checkout(
                str(origin),
                "main",
                dest,
                runner=installer._default_runner,
                commit_sha=sha1,
            )
            self.assertEqual((dest / "f.txt").read_text(encoding="utf-8").strip(), "v1")
            # Re-run on existing checkout MUST succeed and stay pinned at sha1
            installer._ensure_repo_checkout(
                str(origin),
                "main",
                dest,
                runner=installer._default_runner,
                commit_sha=sha1,
            )
            self.assertEqual((dest / "f.txt").read_text(encoding="utf-8").strip(), "v1")

    def test_write_gitlab_token_file_sets_0600_and_rejects_empty(self):
        token_path = self.root / "gitcfg" / "gitlab-token"
        installer.write_gitlab_token_file(
            token_path, token="synthetic-gitlab-pat-for-test-only"
        )
        self.assertTrue(token_path.is_file())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(token_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(token_path.parent.stat().st_mode), 0o700)
        self.assertEqual(
            token_path.read_text(encoding="utf-8").strip(),
            "synthetic-gitlab-pat-for-test-only",
        )
        with self.assertRaises(ValueError):
            installer.write_gitlab_token_file(token_path, token="   ")

    def test_sync_skills_links_allowed_and_skips_excluded(self):
        src = self.root / "src_skills"
        dst = self.root / "dst_skills"
        src.mkdir()
        for name in ("incident-investigation", "gitlab-mr-workflow", "restart-self"):
            d = src / name
            d.mkdir()
            (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")

        result = installer.sync_skills(src, dst, exclude_names={"restart-self"})
        self.assertEqual(
            sorted(result.linked), ["gitlab-mr-workflow", "incident-investigation"]
        )
        self.assertEqual(result.skipped, ["restart-self"])
        self.assertTrue((dst / "incident-investigation").is_symlink())
        self.assertFalse((dst / "restart-self").exists())

    def test_install_plugins_validates_strict_then_installs_active_only(self):
        manifest = {
            "schema_version": 1,
            "plugins": [
                {
                    "name": "homelab",
                    "repo": "https://github.com/Purple-Girafa/antigravity-tools.git",
                    "ref": "main",
                    "plugin_subdir": "plugin/homelab",
                    "profiles": ["agent", "full"],
                    "status": "active",
                },
                {
                    "name": "nats",
                    "repo": "https://github.com/Purple-Girafa/antigravity-messaging.git",
                    "ref": "main",
                    "plugin_subdir": "plugin/nats",
                    "profiles": ["full"],
                    "status": "planned",
                },
            ],
        }
        local_repo = self.root / "local-homelab"
        (local_repo / "plugin" / "homelab").mkdir(parents=True)
        (local_repo / "plugin" / "homelab" / "plugin.json").write_text(
            '{"name":"homelab"}', encoding="utf-8"
        )

        calls: list[list[str]] = []

        def fake_runner(cmd, **_kwargs):
            calls.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

        installed = installer.install_plugins(
            manifest,
            profile="full",
            repos_dir=self.root / "repos",
            runner=fake_runner,
            source_overrides={"homelab": local_repo},
        )
        self.assertEqual(installed, ["homelab"])
        self.assertEqual(calls[0][:3], ["agy", "plugin", "validate"])
        self.assertIn("--strict", calls[0])
        self.assertEqual(calls[1][:3], ["agy", "plugin", "install"])

    def test_repo_manifest_entries_use_allowed_github_repos_and_valid_refs(self):
        manifest_path = Path(__file__).resolve().parent.parent / "manifest.json"
        manifest = installer.load_manifest(manifest_path)
        active = [p for p in manifest["plugins"] if p.get("status") == "active"]
        expected_repos = {
            "homelab": "https://github.com/Purple-Girafa/antigravity-tools.git",
            "homelab-oauth": "https://github.com/Purple-Girafa/antigravity-tools.git",
            "nats": "https://github.com/Purple-Girafa/antigravity-messaging.git",
        }
        got_repos = {p["name"]: str(p.get("repo") or "") for p in active}
        self.assertEqual(got_repos, expected_repos)
        personal = [
            p["name"] for p in active if "personal" in (p.get("profiles") or [])
        ]
        self.assertEqual(personal, ["homelab-oauth"])
        for p in active:
            installer.validate_https_host(
                p["repo"], installer.ALLOWED_GIT_HOSTS, "repo"
            )
            installer._validate_git_ref(str(p.get("ref") or ""))
            sha = p.get("commit_sha")
            if sha is not None:
                self.assertEqual(
                    len(str(sha)), 40, f"{p['name']} must pin full 40-char SHA"
                )
                self.assertTrue(installer.SHA_RE.match(str(sha)))

    def test_cli_install_accepts_personal_profile_and_installs_homelab_oauth(self):
        from unittest import mock

        from antigravity_bootstrap import cli

        manifest_path = Path(__file__).resolve().parent.parent / "manifest.json"
        local_repo = self.root / "local-homelab-oauth"
        (local_repo / "plugin" / "homelab-oauth").mkdir(parents=True)
        (local_repo / "plugin" / "homelab-oauth" / "plugin.json").write_text(
            '{"name":"homelab-oauth"}', encoding="utf-8"
        )
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

        with mock.patch("subprocess.run", side_effect=fake_run):
            rc = cli.main(
                [
                    "--manifest",
                    str(manifest_path),
                    "--config-dir",
                    str(self.root / "cfg"),
                    "install",
                    "--profile",
                    "personal",
                    "--repos-dir",
                    str(self.root / "repos"),
                    "--source-override",
                    f"homelab-oauth={local_repo}",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][:3], ["agy", "plugin", "validate"])
        self.assertTrue(calls[0][3].endswith("plugin/homelab-oauth"))
        self.assertIn("--strict", calls[0])
        self.assertEqual(calls[1][:3], ["agy", "plugin", "install"])
        self.assertTrue(calls[1][3].endswith("plugin/homelab-oauth"))


if __name__ == "__main__":
    unittest.main()
