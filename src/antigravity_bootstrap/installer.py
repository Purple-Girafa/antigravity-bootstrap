#!/usr/bin/env python3
"""Plugin installation, standalone credential setup, and fleet skill symlinking."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import stat
import subprocess
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

DEFAULT_TOKEN_URL = ""
DEFAULT_GIT_URL = ""
DEFAULT_CONFIG_DIR = "~/.config/antigravity-homelab"
DEFAULT_REPOS_DIR = "~/.local/share/antigravity-bootstrap/repos"
DEFAULT_SKILLS_DST = "~/.gemini/config/skills"
ALLOWED_AUTH_HOSTS: frozenset[str] = frozenset()
ALLOWED_GIT_HOSTS: frozenset[str] = frozenset({"github.com"})
SAFE_GIT_USER_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SAFE_GIT_NAME_RE = re.compile(r"^[A-Za-z0-9 ._-]{1,128}$")
SAFE_GIT_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$")
SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


def parse_host_list(raw: str | None) -> frozenset[str]:
    if not raw or not raw.strip():
        return frozenset()
    return frozenset(h.strip().lower().rstrip(".") for h in raw.split(",") if h.strip())


def allowed_auth_hosts(env: Mapping[str, str] | None = None) -> frozenset[str]:
    e = env if env is not None else os.environ
    extra = parse_host_list(
        e.get("BOOTSTRAP_ALLOWED_AUTH_HOSTS") or e.get("ALLOWED_AUTH_HOSTS")
    )
    return ALLOWED_AUTH_HOSTS | extra


def allowed_git_hosts(env: Mapping[str, str] | None = None) -> frozenset[str]:
    e = env if env is not None else os.environ
    extra = parse_host_list(
        e.get("BOOTSTRAP_ALLOWED_GIT_HOSTS") or e.get("ALLOWED_GIT_HOSTS")
    )
    return ALLOWED_GIT_HOSTS | extra


class BootstrapError(Exception):
    """Safe-to-log bootstrap error (never includes secret values)."""


@dataclass(frozen=True)
class SkillSyncResult:
    linked: list[str]
    skipped: list[str]


def validate_https_host(url: str, allowed_hosts: frozenset[str], label: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https" and parts.hostname:
        host = parts.hostname.lower().rstrip(".")
        if host in allowed_hosts:
            return
        raise ValueError(f"{label} host '{host}' is not allowed")
    if parts.scheme == "http" and parts.hostname:
        try:
            if ipaddress.ip_address(parts.hostname).is_loopback:
                return
        except ValueError:
            pass
    raise ValueError(f"{label} must use https to an allowed host")


def load_manifest(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        raise BootstrapError("manifest_invalid_shape")
    return data


def load_skills_policy(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    excludes = data.get("exclude_skills") if isinstance(data, dict) else []
    if not isinstance(excludes, list):
        return set()
    return {str(x).strip() for x in excludes if isinstance(x, str) and x.strip()}


def _write_atomic_mode(path: Path, payload: bytes, mode: int = 0o600) -> Path:
    """Atomically write bytes with initial mode via O_EXCL and 0600 .bak on change."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(path.parent, 0o700)

    if path.is_file():
        try:
            existing = path.read_bytes()
        except OSError:
            existing = None
        if existing is not None and existing != payload:
            bak_path = path.with_name(path.name + ".bak")
            _write_atomic_no_backup(bak_path, existing, 0o600)

    return _write_atomic_no_backup(path, payload, mode)


def _write_atomic_no_backup(path: Path, payload: bytes, mode: int) -> Path:
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}.{secrets.token_hex(6)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(tmp_path), flags, mode)
    try:
        view = memoryview(payload)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.fsync(fd)
    except Exception:
        os.close(fd)
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    else:
        os.close(fd)

    os.replace(tmp_path, path)
    return path


def _write_secret_bytes(path: Path, payload: bytes) -> Path:
    return _write_atomic_mode(path, payload, 0o600)


def write_credentials_file(
    path: Path,
    *,
    username: str,
    app_password: str,
    token_url: str = DEFAULT_TOKEN_URL,
    allowed_hosts: frozenset[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Atomically write 0600 JSON credentials inside a 0700 parent directory."""
    user = username.strip()
    pw = app_password.strip()
    t_url = (token_url or "").strip()
    if not user or not pw:
        raise ValueError("username and app_password must be non-empty")
    if not t_url:
        raise ValueError(
            "token_url is required (pass --token-url or AUTHENTIK_TOKEN_URL)"
        )
    hosts = allowed_hosts if allowed_hosts is not None else allowed_auth_hosts(env)
    validate_https_host(t_url, hosts, "token_url")

    payload = (
        json.dumps(
            {
                "username": user,
                "app_password": pw,
                "token_url": t_url,
            },
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    return _write_secret_bytes(path, payload)


def write_gitlab_token_file(path: Path, *, token: str) -> Path:
    """Atomically write a 0600 GitLab token file without shell history exposure."""
    cleaned = token.strip()
    if not cleaned or any(c in cleaned for c in ("\r", "\n")):
        raise ValueError("gitlab token must be a single non-empty line")
    return _write_secret_bytes(path, (cleaned + "\n").encode("utf-8"))


def write_standalone_gitconfig(
    config_dir: Path,
    *,
    gitlab_user: str,
    git_name: str,
    git_email: str,
    gitlab_url: str = DEFAULT_GIT_URL,
    allowed_hosts: frozenset[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[Path, Path]:
    """Create a standalone Git gitconfig and 0700 credential helper script."""
    g_url = (gitlab_url or "").strip()
    if not g_url:
        raise ValueError(
            "gitlab_url is required (pass --gitlab-url or BOOTSTRAP_GIT_URL)"
        )
    hosts = allowed_hosts if allowed_hosts is not None else allowed_git_hosts(env)
    validate_https_host(g_url, hosts, "gitlab_url")
    if not SAFE_GIT_USER_RE.match(gitlab_user):
        raise ValueError("gitlab_user contains disallowed characters")
    if not SAFE_GIT_NAME_RE.match(git_name):
        raise ValueError("git_name contains disallowed characters")
    if not SAFE_GIT_EMAIL_RE.match(git_email):
        raise ValueError("git_email contains disallowed characters")

    config_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(config_dir, 0o700)

    token_file = config_dir / "gitlab-token"
    helper_path = config_dir / "gitlab-credential-helper.sh"
    helper_script = (
        "#!/bin/sh\n"
        "set -eu\n"
        f'TOKEN_FILE="{token_file}"\n'
        'if [ "${1:-}" != "get" ]; then exit 0; fi\n'
        'if [ ! -f "$TOKEN_FILE" ]; then exit 1; fi\n'
        f'printf "username=%s\\n" "{gitlab_user}"\n'
        'printf "password=%s\\n" "$(tr -d "\\r\\n" < "$TOKEN_FILE")"\n'
    )
    _write_atomic_mode(helper_path, helper_script.encode("utf-8"), 0o700)

    gitconfig_path = config_dir / "gitconfig"
    gitconfig_body = (
        "[user]\n"
        f"\tname = {git_name}\n"
        f"\temail = {git_email}\n"
        f'[credential "{g_url}"]\n'
        "\thelper =\n"
        f"\thelper = {helper_path}\n"
    )
    _write_atomic_mode(gitconfig_path, gitconfig_body.encode("utf-8"), 0o600)
    return gitconfig_path, helper_path


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def sync_skills(
    source_dir: Path,
    target_dir: Path,
    *,
    exclude_names: Iterable[str] = (),
) -> SkillSyncResult:
    """Symlink applicable SKILL.md folders from source_dir into target_dir."""
    excludes = set(exclude_names)
    target_dir.mkdir(parents=True, exist_ok=True)
    linked: list[str] = []
    skipped: list[str] = []

    if not source_dir.is_dir():
        return SkillSyncResult(linked=linked, skipped=skipped)

    for entry in sorted(source_dir.iterdir()):
        if not entry.is_dir() or not (entry / "SKILL.md").is_file():
            continue
        if entry.name in excludes:
            skipped.append(entry.name)
            continue
        dst = target_dir / entry.name
        if dst.is_symlink():
            if not _is_within(dst, source_dir):
                skipped.append(entry.name)
                continue
            dst.unlink()
        elif dst.exists():
            skipped.append(entry.name)
            continue
        dst.symlink_to(entry)
        linked.append(entry.name)

    return SkillSyncResult(linked=linked, skipped=skipped)


def _default_runner(
    cmd: list[str], *, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=dict(env) if env is not None else None,
        check=False,
    )


def _validate_git_ref(ref: str) -> str:
    cleaned = ref.strip()
    if not cleaned or cleaned.startswith("-") or not SAFE_GIT_REF_RE.match(cleaned):
        raise ValueError(f"invalid git ref '{ref}'")
    return cleaned


def _ensure_repo_checkout(
    repo_url: str,
    ref: str,
    dest: Path,
    runner: Callable[..., subprocess.CompletedProcess],
    env: Mapping[str, str] | None = None,
    commit_sha: str | None = None,
    allowed_hosts: frozenset[str] | None = None,
) -> Path:
    hosts = allowed_hosts if allowed_hosts is not None else allowed_git_hosts(env)
    validate_https_host(repo_url, hosts, "repo")
    safe_ref = _validate_git_ref(ref)
    pinned_sha: str | None = None
    if commit_sha is not None:
        pinned_sha = commit_sha.strip()
        if not SHA_RE.match(pinned_sha):
            raise ValueError("invalid commit_sha")
    dest.parent.mkdir(parents=True, exist_ok=True)

    if (dest / ".git").is_dir():
        origin_p = runner(
            ["git", "-C", str(dest), "remote", "get-url", "origin"], env=env
        )
        if origin_p.returncode != 0 or origin_p.stdout.strip() != repo_url:
            raise BootstrapError("git_origin_url_mismatch")
        if pinned_sha is not None:
            cmds = (
                ["git", "-C", str(dest), "fetch", "origin", safe_ref],
                ["git", "-C", str(dest), "checkout", "--detach", pinned_sha],
            )
        else:
            cmds = (
                ["git", "-C", str(dest), "fetch", "origin", safe_ref],
                ["git", "-C", str(dest), "checkout", safe_ref],
                ["git", "-C", str(dest), "pull", "--ff-only", "origin", safe_ref],
            )
        for cmd in cmds:
            proc = runner(cmd, env=env)
            if proc.returncode != 0:
                raise BootstrapError(
                    f"git_update_failed: {cmd[2]} exit {proc.returncode}"
                )
    else:
        if pinned_sha is not None:
            proc = runner(
                ["git", "clone", "--no-checkout", "--", repo_url, str(dest)],
                env=env,
            )
            if proc.returncode != 0:
                raise BootstrapError(f"git_clone_failed: exit {proc.returncode}")
            co = runner(
                ["git", "-C", str(dest), "checkout", "--detach", pinned_sha],
                env=env,
            )
            if co.returncode != 0:
                raise BootstrapError(f"git_checkout_failed: exit {co.returncode}")
        else:
            proc = runner(
                ["git", "clone", "--branch", safe_ref, "--", repo_url, str(dest)],
                env=env,
            )
            if proc.returncode != 0:
                raise BootstrapError(f"git_clone_failed: exit {proc.returncode}")

    if pinned_sha is not None:
        head_p = runner(["git", "-C", str(dest), "rev-parse", "HEAD"], env=env)
        head = (head_p.stdout or "").strip()
        if head_p.returncode != 0 or not head.startswith(pinned_sha):
            raise BootstrapError("git_commit_sha_mismatch")
    return dest


def install_plugins(
    manifest: dict[str, Any],
    *,
    profile: str,
    repos_dir: Path,
    runner: Callable[..., subprocess.CompletedProcess] = _default_runner,
    source_overrides: Mapping[str, Path] | None = None,
    git_env: Mapping[str, str] | None = None,
    allowed_hosts: frozenset[str] | None = None,
) -> list[str]:
    """Validate (--strict) and install every active plugin matching profile."""
    overrides = source_overrides or {}
    installed: list[str] = []

    for entry in manifest.get("plugins", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("status") != "active":
            continue
        profiles = entry.get("profiles") or []
        if profile not in profiles:
            continue

        name = str(entry["name"])
        subdir = str(entry.get("plugin_subdir") or ".")
        if name in overrides:
            repo_path = Path(overrides[name])
        else:
            repo_path = _ensure_repo_checkout(
                str(entry["repo"]),
                str(entry.get("ref") or "main"),
                repos_dir / name,
                runner=runner,
                env=git_env,
                commit_sha=entry.get("commit_sha"),
                allowed_hosts=allowed_hosts,
            )

        plugin_dir = repo_path / subdir
        if not (plugin_dir / "plugin.json").is_file():
            raise BootstrapError(f"plugin_manifest_missing: {name}")

        v_proc = runner(["agy", "plugin", "validate", str(plugin_dir), "--strict"])
        if v_proc.returncode != 0:
            raise BootstrapError(f"plugin_validation_failed: {name}")

        i_proc = runner(["agy", "plugin", "install", str(plugin_dir)])
        if i_proc.returncode != 0:
            raise BootstrapError(f"plugin_install_failed: {name}")

        installed.append(name)

    return installed


def check_file_mode_0600(path: Path) -> bool:
    if not path.is_file():
        return False
    if os.name != "posix":
        return True
    return (stat.S_IMODE(path.stat().st_mode) & 0o077) == 0
