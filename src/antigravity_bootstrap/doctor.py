#!/usr/bin/env python3
"""Zero-secret environment and public-endpoint doctor for Antigravity homelab."""

from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import stat
import subprocess
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

PUBLIC_ENDPOINTS: tuple[tuple[str, str], ...] = ()


def parse_endpoints(items: Iterable[str]) -> tuple[tuple[str, str], ...]:
    """Parse 'label=url' or bare 'url' specs into (label, url) tuples."""
    parsed: list[tuple[str, str]] = []
    for raw in items:
        item = raw.strip()
        if not item:
            continue
        if "=" in item and not item.startswith(("https://", "wss://")):
            label, url = item.split("=", 1)
            label, url = label.strip(), url.strip()
        else:
            url = item
            label = urllib.parse.urlsplit(url).hostname or url
        if label and url:
            parsed.append((label, url))
    return tuple(parsed)


def load_endpoints(
    env: Mapping[str, str] | None = None,
) -> tuple[tuple[str, str], ...]:
    """Read optional probe endpoints from BOOTSTRAP_ENDPOINTS (comma-separated)."""
    e = env if env is not None else os.environ
    raw = (e.get("BOOTSTRAP_ENDPOINTS") or "").strip()
    if not raw:
        return PUBLIC_ENDPOINTS
    return parse_endpoints(raw.split(","))


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str  # "pass", "warn", "fail"
    detail: str


@dataclass(frozen=True)
class DoctorReport:
    ok: bool
    checks: list[CheckResult]

    def to_dict(self) -> dict:
        return {"ok": self.ok, "checks": [asdict(c) for c in self.checks]}


def _check_secret_file(path: Path, name: str, missing_note: str) -> CheckResult:
    """Verify a secret file's presence and 0600 mode without reading its content."""
    if not path.is_file():
        return CheckResult(name=name, status="warn", detail=missing_note)
    if os.name == "posix":
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            return CheckResult(
                name=name,
                status="fail",
                detail=f"{path} has mode {oct(mode)}; must be 0o600",
            )
    return CheckResult(
        name=name,
        status="pass",
        detail=f"{path} exists with owner-only permissions",
    )


def check_credentials_file(path: Path) -> CheckResult:
    """Verify credentials file presence and 0600 mode without reading its content."""
    return _check_secret_file(
        path,
        "credentials_file",
        f"not found at {path} (ok if using host headers helper or OAuth)",
    )


def check_gitlab_token_file(path: Path) -> CheckResult:
    """Verify gitlab-token file presence and 0600 mode without reading its content."""
    return _check_secret_file(
        path,
        "gitlab_token_file",
        f"not found at {path} (run install --configure-gitlab-token if using standalone git)",
    )


def default_probe(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    """Probe HTTPS or WSS endpoint without following redirects or sending secrets."""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname
    if not host:
        return (False, "invalid_url")
    port = parsed.port or 443
    ctx = ssl.create_default_context()

    if parsed.scheme == "wss":
        try:
            with socket.create_connection((host, port), timeout=timeout) as sock:
                with ctx.wrap_socket(sock, server_hostname=host):
                    return (True, "tls_ok")
        except Exception as exc:
            return (False, f"tls_error:{type(exc).__name__}")

    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
    try:
        target = parsed.path or "/"
        if parsed.query:
            target = f"{target}?{parsed.query}"
        conn.request("GET", target, headers={"User-Agent": "antigravity-doctor/0.1"})
        resp = conn.getresponse()
        resp.read()
        if 200 <= resp.status < 400:
            return (True, f"http_{resp.status}")
        return (False, f"http_{resp.status}")
    except Exception as exc:
        return (False, f"http_error:{type(exc).__name__}")
    finally:
        conn.close()


def _default_runner(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)


def run_doctor(
    *,
    credentials_path: Path,
    gitconfig_path: Path,
    gitlab_token_path: Path | None = None,
    endpoints: Iterable[tuple[str, str]] | None = None,
    env: Mapping[str, str] | None = None,
    runner: Callable[[list[str]], subprocess.CompletedProcess] = _default_runner,
    probe: Callable[[str, float], tuple[bool, str]] = default_probe,
    timeout: float = 5.0,
) -> DoctorReport:
    checks: list[CheckResult] = []

    try:
        p = runner(["agy", "plugin", "list", "--json"])
        if p.returncode == 0:
            items = json.loads(p.stdout or "[]")
            names = [
                str(x.get("name"))
                for x in items
                if isinstance(x, dict) and x.get("name")
            ]
            checks.append(
                CheckResult(
                    name="agy_plugins",
                    status="pass" if "homelab" in names else "warn",
                    detail=f"installed={','.join(names) or 'none'}",
                )
            )
        else:
            checks.append(
                CheckResult(
                    name="agy_plugins",
                    status="fail",
                    detail=f"agy plugin list exited {p.returncode}",
                )
            )
    except FileNotFoundError:
        checks.append(
            CheckResult(
                name="agy_plugins",
                status="fail",
                detail="agy binary not found on PATH",
            )
        )
    except Exception as exc:
        checks.append(
            CheckResult(
                name="agy_plugins",
                status="fail",
                detail=f"agy check error: {type(exc).__name__}",
            )
        )

    checks.append(check_credentials_file(credentials_path))
    checks.append(
        check_gitlab_token_file(
            gitlab_token_path
            if gitlab_token_path is not None
            else gitconfig_path.parent / "gitlab-token"
        )
    )

    if gitconfig_path.is_file():
        checks.append(
            CheckResult(
                name="standalone_gitconfig",
                status="pass",
                detail=f"present at {gitconfig_path}",
            )
        )
    else:
        checks.append(
            CheckResult(
                name="standalone_gitconfig",
                status="warn",
                detail=f"not configured at {gitconfig_path}",
            )
        )

    target_endpoints = (
        tuple(endpoints) if endpoints is not None else load_endpoints(env)
    )
    for label, url in target_endpoints:
        ok, detail = probe(url, timeout)
        checks.append(
            CheckResult(
                name=f"endpoint:{label}",
                status="pass" if ok else "fail",
                detail=detail,
            )
        )

    overall_ok = all(c.status != "fail" for c in checks)
    return DoctorReport(ok=overall_ok, checks=checks)
