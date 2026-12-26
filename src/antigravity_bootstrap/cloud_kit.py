#!/usr/bin/env python3
"""Generate ready-to-upload assets for Antigravity Cloud Remote Agents."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

SKILL_NAME = "homelab-cloud-ops"

SKILL_MD = """---
name: homelab-cloud-ops
description: >-
  Operate against self-hosted public MCP and Git endpoints from Antigravity Cloud
  Remote Agents or Remote Control sessions. Use when working with Git,
  MCP servers, KB MCP, or repository engineering standards from a cloud session.
---

# Cloud Operations

## Rules

1. Never print, log, paste, or commit secrets, tokens, or passwords.
2. Never hardcode credentials in `.agents/environment.json` or setup scripts.
   Use Antigravity **Network secrets** (host-scoped outbound header injection)
   for any API tokens or bearer headers.
3. Follow repository engineering standards: branch from `main`, TDD failing
   tests first, full MR/PR template headings, wait for green CI, and independent
   review before merge.
4. No AI attribution lines in commits or MR descriptions, and no em dashes in
   user-facing text or docs.

## Public Endpoints (replace with your own deployment URLs)

- OIDC Token Endpoint: `https://auth.example.com/application/o/token/`
- Tools MCP: `https://mcp.example.com/mcp`
- Knowledge Base MCP: `https://kb-mcp.example.com/mcp`
- Git Forge: `https://git.example.com`
- NATS WebSocket: `wss://nats.example.com`

## When You Need Full Local Plugins, NATS, or LAN Tools

Use **Antigravity Remote Control** (`agy remote-control start` on a workstation
or always-on host) and switch instances on `https://antigravity.google.com`
to drive your local plugin suite directly from any desktop or mobile browser.
"""

ENVIRONMENT_JSON = {
    "install": "python3 --version && git --version",
    "terminals": [],
}

CLOUD_SETUP_MD = """# Antigravity Cloud Setup (Remote Control and Remote Agents)

There are two ways to use your Antigravity plugins and self-hosted endpoints
from the web or mobile at `https://antigravity.google.com`.

## Option A (Recommended): Antigravity Remote Control

Remote Control connects `https://antigravity.google.com` directly to an
always-on workstation or VM running Antigravity with all local plugins
(`homelab`, NATS, hooks, and local checkouts) intact.

Security note: while Remote Control is enabled, your authenticated Google web
session can drive the local trusted plugin suite on that host. Enable it only
on machines you control and stop the daemon (`agy remote-control stop`) when
remote access is no longer needed.

1. On your workstation or VM, complete local bootstrap:
   ```bash
   sh install.sh install --profile agent
   sh install.sh doctor
   ```
2. Start the headless Remote Control daemon:
   ```bash
   agy remote-control start --name "workstation-main"
   agy remote-control status
   ```
3. Open `https://antigravity.google.com` on desktop or mobile, open the
   instance switcher, and select `workstation-main`.

## Option B: Antigravity Remote Agents (Google-Managed Cloud Sandbox)

Remote Agents runs in an isolated Google-managed cloud sandbox without keeping
a local machine online. Because private custom plugins are not in the public
Antigravity Marketplace, configure Remote Agents with these three native pieces:

1. **Upload the personal skill:**
   - Open `https://antigravity.google.com` -> **Plugins > Skills > + Add Skill**.
   - Upload `homelab-cloud-ops.zip` (generated alongside this guide).
   - Uploaded personal skills sync across all of your Remote Agent conversations.
2. **Attach `.agents/environment.json` (optional):**
   - Copy `environment.json` to `.agents/environment.json` in attached repos
     to run non-secret package/tool installation on fresh cloud environments.
3. **Configure Network secrets with a dedicated cloud identity:**
   - Cloud Remote Agents must use their **own dedicated, independently revocable
     cloud identity** and must **never** reuse primary workstation credentials
     or long-lived admin tokens.
   - Mint a dedicated, least-scope, short-lived token for that cloud identity
     (for example a personal access token scoped to `read_repository` with
     expiry of 30 days or less).
   - Open **Settings > Environment > Network secrets > + Add secret** (or run
     `/credentials` inside `agy --remote-agent`) and scope each secret strictly
     to its single target host (such as `git.example.com`). Antigravity's proxy
     injects the header only on outbound HTTPS requests to that host so the
     token is never readable inside the sandbox container.
"""


def generate_cloud_kit(output_dir: Path) -> dict[str, Path]:
    """Write Cloud Remote Agents skill folder, zip archive, env template, and guide."""
    output_dir.mkdir(parents=True, exist_ok=True)
    skill_dir = output_dir / "skills" / SKILL_NAME
    skill_dir.mkdir(parents=True, exist_ok=True)

    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(SKILL_MD, encoding="utf-8")

    skill_zip = output_dir / f"{SKILL_NAME}.zip"
    with zipfile.ZipFile(skill_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(skill_md, arcname=f"{SKILL_NAME}/SKILL.md")

    env_json = output_dir / "environment.json"
    env_json.write_text(json.dumps(ENVIRONMENT_JSON, indent=2) + "\n", encoding="utf-8")

    setup_md = output_dir / "CLOUD-SETUP.md"
    setup_md.write_text(CLOUD_SETUP_MD, encoding="utf-8")

    return {
        "skill_dir": skill_dir,
        "skill_md": skill_md,
        "skill_zip": skill_zip,
        "environment_json": env_json,
        "cloud_setup_md": setup_md,
    }
