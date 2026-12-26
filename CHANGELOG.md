# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.4] - 2026-12-26

### Changed
- Preserve executable (`0755`) script file modes in published release snapshots and bump package `__version__` and `README.md` badge to `0.1.4`.

## [0.1.3] - 2026-12-26

### Added
- Add `ruff.toml` with explicit `target-version = "py310"` and `[lint]` rule selection (`E4`, `E7`, `E9`, `F`) so `ruff check .` runs cleanly across Ruff versions (`0.15.x` and `0.17.x`).

### Changed
- Bump package `__version__` and `README.md` badge to `0.1.3`.

## [0.1.2] - 2026-12-26

### Changed
- Update `manifest.json`, `README.md`, and unit tests to reference the normalized public GitHub repositories `Purple-Girafa/antigravity-tools` and `Purple-Girafa/antigravity-messaging`.
- Bump package `__version__` and `README.md` badge to `0.1.2`.

## [0.1.1] - 2026-12-26

### Added
- Purple Girafa logo (`assets/logo.png`) and Apache-2.0 copyright `NOTICE`.

### Changed
- Standardize `README.md` header, badges, callouts, and License footer to match the Purple Girafa GitHub README template.
- Bump package `__version__` to `0.1.1`.

## [0.1.0] - 2026-12-25

### Changed
- Relicense under Apache-2.0, repoint `manifest.json` plugin repositories to `Purple-Girafa` GitHub repositories (`antigravity-plugin-tools`, `antigravity-plugin-nats`), and parameterize auth hosts, Git hosts, doctor endpoints, and Cloud Kit examples via CLI flags and environment variables.
- Updated `nats` and `homelab-oauth` plugin entries in `manifest.json` under the `full` and `personal` profiles.

### Fixed
- Harden atomic secret writes (`O_EXCL`, no redundant post-write chmod, `0600` `.bak` backups on overwrite), strict git identity validation, direct `token_file` path in helper, pinned `commit_sha` + `origin` URL + leading-dash ref checks in `_ensure_repo_checkout`, and source-dir check before replacing skill symlinks.

### Added
- Declarative plugin catalog `manifest.json` and skill exclusion policy `skills-policy.json`.
- Pure Python 3 stdlib installer (`src/antigravity_bootstrap/installer.py`) with strict plugin validation (`agy plugin validate --strict`), atomic `0600` OIDC credentials writer, standalone Git gitconfig generator, and curated skill symlinker.
- Zero-secret `doctor` verifier (`src/antigravity_bootstrap/doctor.py`) checking `agy` plugins, `0600` credential permissions, standalone gitconfig, and configured endpoint reachability.
- Cloud Remote Agents Kit generator (`src/antigravity_bootstrap/cloud_kit.py`) producing an uploadable `< 2 MiB` personal skill archive (`homelab-cloud-ops.zip`), `environment.json` template, and `CLOUD-SETUP.md`.
- Executable CLI (`bootstrap.py`, `src/antigravity_bootstrap/cli.py`), POSIX wrapper (`install.sh`), hermetic unit tests (`tests/`), and CI verification pipeline.
