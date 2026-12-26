<p align="center"><img src="assets/logo.png" alt="Purple Girafa logo" width="100"></p>

<h1 align="center">Antigravity Bootstrap</h1>

<p align="center"><b>Standalone installer, doctor verifier, and Cloud Remote Agents Kit for Google Antigravity</b></p>

<p align="center">Zero pip dependencies. Strict plugin validation. Mode 0600 credentials by default.</p>

<p align="center">
<img src="https://img.shields.io/badge/version-0.1.4-8a2be2" alt="version 0.1.4">
<img src="https://img.shields.io/badge/python-3.10%2B-6a0dad" alt="Python 3.10 or newer">
<img src="https://img.shields.io/badge/license-Apache--2.0-4b0891" alt="license Apache-2.0">
</p>

> [!CAUTION]
> <sub>Credentials and Git tokens written under `~/.config/antigravity-homelab/` are private to your user (mode 0600). Never share or commit them.</sub>

> [!IMPORTANT]
> <sub>You need Google Antigravity (`agy`), `git`, and Python 3.10+, plus your own OIDC auth and MCP/Git endpoints when configuring standalone credentials.</sub>

Standalone installer, health verifier (`doctor`), and Cloud Remote Agents Kit for configuring Google Antigravity plugins and OIDC-authenticated MCP / NATS endpoints.

## Quick start (fresh macOS or Linux machine)

Prerequisites: Google Antigravity CLI (`agy`) or Desktop App, `git`, and Python 3.10+ (standard library only, zero `pip` packages).

```bash
git clone https://github.com/Purple-Girafa/antigravity-bootstrap.git
cd antigravity-bootstrap

# Inspect the plugin catalog
sh install.sh list

# Install active plugins and write 0600 standalone OIDC + Git credentials
sh install.sh install --profile agent \
  --configure-credentials \
  --token-url https://auth.example.com/application/o/token/ \
  --allowed-auth-hosts auth.example.com \
  --configure-gitconfig \
  --gitlab-url https://git.example.com \
  --allowed-git-hosts git.example.com \
  --configure-gitlab-token

# Verify Antigravity plugins, credential permissions, and configured endpoints
sh install.sh doctor \
  --endpoint https://auth.example.com/.well-known/openid-configuration \
  --endpoint https://mcp.example.com/.well-known/oauth-protected-resource
```

To install from a local plugin checkout without cloning from GitHub:

```bash
sh install.sh install --profile agent --source-override homelab=/path/to/antigravity-tools
```

To also link curated skills (skipping skills listed in `skills-policy.json`):

```bash
sh install.sh install --profile agent --skills-source /path/to/skills
```

## Configuration via environment variables

| Variable | Description | Example |
|---|---|---|
| `AUTHENTIK_TOKEN_URL` | OIDC token endpoint URL for `--configure-credentials` | `https://auth.example.com/application/o/token/` |
| `BOOTSTRAP_ALLOWED_AUTH_HOSTS` | Allowed HTTPS hosts for `token_url` | `auth.example.com` |
| `BOOTSTRAP_GIT_URL` | Git forge base URL for `--configure-gitconfig` | `https://git.example.com` |
| `BOOTSTRAP_ALLOWED_GIT_HOSTS` | Additional allowed HTTPS Git hosts (beyond `github.com`) | `git.example.com` |
| `BOOTSTRAP_ENDPOINTS` | Comma-separated `url` or `label=url` endpoints for `doctor` | `https://mcp.example.com/health,wss://nats.example.com` |

## Cloud Remote Agents and Remote Control

Generate the uploadable personal skill bundle (`homelab-cloud-ops.zip`), `.agents/environment.json` template, and setup guide (`CLOUD-SETUP.md`):

```bash
sh install.sh cloud-kit --out ./dist/cloud-kit
```

- **Option A (full plugins on web and mobile):** run `agy remote-control start` on a workstation or VM and select it on `https://antigravity.google.com`.
- **Option B (Google-managed cloud sandbox):** upload `homelab-cloud-ops.zip` under **Plugins > Skills > + Add Skill** and add host-scoped **Network secrets** for any public endpoints.

## Security properties

- Never reads or prints secret values in `doctor` or command output.
- Writes `~/.config/antigravity-homelab/credentials.json` atomically with `0600` permissions inside a `0700` directory and validates that `token_url` is on an explicitly allowed HTTPS auth host.
- Validates every plugin with `agy plugin validate --strict` before calling `agy plugin install`.
- Standalone git credential helper lives under `~/.config/antigravity-homelab/` with zero external agent dependencies.

## Test and lint

```bash
ruff check .
ruff format --check .
shellcheck -x -S warning install.sh
python3 -m compileall -q bootstrap.py src tests
sh -n install.sh
python3 -m unittest discover -s tests -v
```

## License

Apache-2.0. See [LICENSE](LICENSE).

Copyright 2026 Purple Girafa. See [NOTICE](NOTICE).
