#!/usr/bin/env python3
"""CLI entrypoint for antigravity-bootstrap."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from antigravity_bootstrap import cloud_kit, doctor, installer


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _cmd_list(args: argparse.Namespace) -> int:
    manifest = installer.load_manifest(Path(args.manifest))
    for p in manifest.get("plugins", []):
        if not isinstance(p, dict):
            continue
        profs = ",".join(p.get("profiles") or [])
        print(
            f"{p.get('name'):12s} status={p.get('status'):8s} "
            f"profiles=[{profs}] ref={p.get('ref')} repo={p.get('repo')}"
        )
    return 0


def _cmd_install(args: argparse.Namespace) -> int:
    manifest = installer.load_manifest(Path(args.manifest))
    config_dir = Path(os.path.expanduser(args.config_dir))
    cred_path = config_dir / "credentials.json"

    if args.configure_credentials:
        username = args.username or os.environ.get("AUTHENTIK_USERNAME") or ""
        if not username and not args.non_interactive:
            username = input("Authentik username: ").strip()
        app_password = os.environ.get("AUTHENTIK_APP_PASSWORD") or ""
        if not app_password and not args.non_interactive:
            app_password = getpass.getpass("Authentik app password (hidden): ").strip()
        if not username or not app_password:
            print(
                "Error: provide Authentik username and app password (prompt or env).",
                file=sys.stderr,
            )
            return 2
        token_url = args.token_url or os.environ.get("AUTHENTIK_TOKEN_URL") or ""
        auth_hosts = (
            installer.parse_host_list(args.allowed_auth_hosts)
            if args.allowed_auth_hosts
            else None
        )
        installer.write_credentials_file(
            cred_path,
            username=username,
            app_password=app_password,
            token_url=token_url,
            allowed_hosts=auth_hosts,
        )
        print(f"Wrote 0600 credentials file: {cred_path}")

    if args.configure_gitconfig:
        gl_user = args.gitlab_user or args.username or "antigravity"
        git_name = args.git_name or gl_user
        git_email = args.git_email or f"{gl_user}@example.com"
        gl_url = args.gitlab_url or os.environ.get("BOOTSTRAP_GIT_URL") or ""
        git_hosts = (
            installer.ALLOWED_GIT_HOSTS
            | installer.parse_host_list(args.allowed_git_hosts)
            if args.allowed_git_hosts
            else None
        )
        cfg_path, helper_path = installer.write_standalone_gitconfig(
            config_dir,
            gitlab_user=gl_user,
            git_name=git_name,
            git_email=git_email,
            gitlab_url=gl_url,
            allowed_hosts=git_hosts,
        )
        print(f"Wrote standalone gitconfig: {cfg_path} (helper: {helper_path})")

    if args.configure_gitlab_token:
        gl_token = os.environ.get("GITLAB_TOKEN") or ""
        if not gl_token and not args.non_interactive:
            gl_token = getpass.getpass("GitLab token (hidden): ").strip()
        if not gl_token:
            print(
                "Error: provide GitLab token (hidden prompt or GITLAB_TOKEN env).",
                file=sys.stderr,
            )
            return 2
        tok_path = installer.write_gitlab_token_file(
            config_dir / "gitlab-token", token=gl_token
        )
        print(f"Wrote 0600 GitLab token file: {tok_path}")

    overrides: dict[str, Path] = {}
    for item in args.source_override or []:
        if "=" not in item:
            print(
                f"Invalid --source-override '{item}' (expected name=path)",
                file=sys.stderr,
            )
            return 2
        k, v = item.split("=", 1)
        overrides[k.strip()] = Path(os.path.expanduser(v.strip()))

    git_env = dict(os.environ)
    cfg_candidate = config_dir / "gitconfig"
    if not git_env.get("GIT_CONFIG_GLOBAL") and cfg_candidate.is_file():
        git_env["GIT_CONFIG_GLOBAL"] = str(cfg_candidate)

    git_hosts = (
        installer.ALLOWED_GIT_HOSTS | installer.parse_host_list(args.allowed_git_hosts)
        if args.allowed_git_hosts
        else None
    )
    installed = installer.install_plugins(
        manifest,
        profile=args.profile,
        repos_dir=Path(os.path.expanduser(args.repos_dir)),
        source_overrides=overrides,
        git_env=git_env,
        allowed_hosts=git_hosts,
    )
    print(f"Installed plugins ({args.profile}): {', '.join(installed) or 'none'}")

    if args.skills_source:
        excludes = installer.load_skills_policy(Path(args.skills_policy))
        res = installer.sync_skills(
            Path(os.path.expanduser(args.skills_source)),
            Path(os.path.expanduser(args.skills_target)),
            exclude_names=excludes,
        )
        print(f"Skills synced: {len(res.linked)} linked, {len(res.skipped)} skipped")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    config_dir = Path(os.path.expanduser(args.config_dir))
    endpoints = doctor.parse_endpoints(args.endpoint) if args.endpoint else None
    report = doctor.run_doctor(
        credentials_path=config_dir / "credentials.json",
        gitconfig_path=config_dir / "gitconfig",
        gitlab_token_path=config_dir / "gitlab-token",
        endpoints=endpoints,
        timeout=args.timeout,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        for c in report.checks:
            print(f"[{c.status.upper():4s}] {c.name}: {c.detail}")
    return 0 if report.ok else 1


def _cmd_cloud_kit(args: argparse.Namespace) -> int:
    out = Path(os.path.expanduser(args.out))
    artifacts = cloud_kit.generate_cloud_kit(out)
    for key, path in artifacts.items():
        print(f"{key}: {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    root = _repo_root()
    p = argparse.ArgumentParser(
        prog="bootstrap.py",
        description="Zero-Claude-Code installer, doctor, and Cloud Kit for Antigravity.",
    )
    p.add_argument(
        "--manifest",
        default=str(root / "manifest.json"),
        help="Path to plugin manifest.json",
    )
    p.add_argument(
        "--config-dir",
        default=installer.DEFAULT_CONFIG_DIR,
        help="Standalone Antigravity homelab config dir",
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List plugins in manifest.json")
    p_list.set_defaults(func=_cmd_list)

    p_inst = sub.add_parser("install", help="Validate and install Antigravity plugins")
    p_inst.add_argument(
        "--profile", choices=("agent", "personal", "full"), default="agent"
    )
    p_inst.add_argument("--repos-dir", default=installer.DEFAULT_REPOS_DIR)
    p_inst.add_argument("--source-override", action="append", default=[])
    p_inst.add_argument("--configure-credentials", action="store_true")
    p_inst.add_argument("--username", default="")
    p_inst.add_argument("--token-url", default=installer.DEFAULT_TOKEN_URL)
    p_inst.add_argument("--allowed-auth-hosts", default="")
    p_inst.add_argument("--allowed-git-hosts", default="")
    p_inst.add_argument("--configure-gitconfig", action="store_true")
    p_inst.add_argument("--configure-gitlab-token", action="store_true")
    p_inst.add_argument("--gitlab-url", default=installer.DEFAULT_GIT_URL)
    p_inst.add_argument("--gitlab-user", default="")
    p_inst.add_argument("--git-name", default="")
    p_inst.add_argument("--git-email", default="")
    p_inst.add_argument("--skills-source", default="")
    p_inst.add_argument("--skills-target", default=installer.DEFAULT_SKILLS_DST)
    p_inst.add_argument("--skills-policy", default=str(root / "skills-policy.json"))
    p_inst.add_argument("--non-interactive", action="store_true")
    p_inst.set_defaults(func=_cmd_install)

    p_doc = sub.add_parser(
        "doctor", help="Run zero-secret environment and endpoint checks"
    )
    p_doc.add_argument("--json", action="store_true")
    p_doc.add_argument("--timeout", type=float, default=5.0)
    p_doc.add_argument(
        "--endpoint",
        action="append",
        default=[],
        help="Endpoint to probe (url or label=url; repeatable, or set BOOTSTRAP_ENDPOINTS)",
    )
    p_doc.set_defaults(func=_cmd_doctor)

    p_ck = sub.add_parser("cloud-kit", help="Generate Cloud Remote Agents assets")
    p_ck.add_argument("--out", default="./dist/cloud-kit")
    p_ck.set_defaults(func=_cmd_cloud_kit)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (installer.BootstrapError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
