# Philo-B2 · Enshrouded dedicated server Egg

[简体中文](README.md) · **English**

**Stable release: v1.1.1 | Platform: Pterodactyl Panel / Wings | Linux amd64 | First-party code: MIT**

Philo-B2 is an independent community Egg and container-image project for Enshrouded dedicated servers. It uses the native Pterodactyl installation and management workflow, SteamCMD to obtain the Windows dedicated server, and GE-Proton to run it. No private host coordinator, fixed instance identity or private license is required.

[Release and downloads](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1) · [Official Egg](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/Philo-B2-v1.1.1-egg.json) · [Deployment guide (English)](docs/DEPLOYMENT.en.md) · [Operations (Chinese)](OPERATIONS.md) · [SHA-256 checksums](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/SHA256SUMS)

The [repository copy of the stable Egg](Philo-B2-v1.1.1-egg.json) is byte-identical to the release asset. Prefer the release and verify SHA-256.

> The public tags preserve the tested RC2-F2 images. Their internal RC2 identity is intentional. The repository root exposes only the public Egg; development candidates are in `tools/candidates/` and historical test fixtures in `tests/fixtures/eggs/`. See [release scope](docs/v1.1.1-release.md).

## Pterodactyl Panel 2.0 production deployment validation

**2026-12-17 (UTC+8): Philo-B2 v1.1.1 passed end-to-end deployment and live gameplay acceptance testing on the stable Pterodactyl Panel v2.0.0 release.**

Tested environment: Debian 13 (Linux amd64) / Docker Engine 29.10.2 / [Panel v2.0.0](https://github.com/pterodactyl/panel/releases/tag/v2.0.0) / Wings v1.13.6 / [Philo-B2 v1.1.1 stable Egg and both published images](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1) / Steam public branch Build 27410843. The deployment used the published release artifacts and native Panel installation and management workflows, without modifying the B2 release source or images.

| Validation item | Actual result and evidence |
|---|---|
| Egg import, instance creation and fresh installation | Passed; native Panel installation succeeded and the published runtime image started normally. |
| Automatic updates and file validation | Passed; SteamCMD succeeded after retrying with fresh metadata, reporting `B2_INSTALL_OK BUILD_ID=27410843`. |
| Startup and world loading | Passed; `B2_READY: HostOnline`, `Savegame deserialization`, and the game transitioned from `LoadEcsScene` to `Run`. |
| Actual client connection and permissions | Passed; the maintainer confirmed entering the game world, all four role passwords (Admin / Friend / Guest / Visitor), and the Custom difficulty configuration. |
| Graceful shutdown and process cleanup | Passed; `B2_NO_LIVE_RESIDUAL_PROCESSES`, `outcome=STOPPED_DRAINED`, `exit=0`, and the Panel returned to Offline. |
| Subsequent startup and restart | Passed; startup and restart succeeded with automatic updates and validation disabled, and the world and custom settings loaded normally. |
| Service recovery after host reboot | Passed; Panel, Wings, Docker and other essential services recovered, followed by successful game startup and actual client connection testing through the Panel-managed deployment. |

**Evidence:** This post-release production deployment was validated by the maintainer using actual installation/startup logs, Panel status, game client tests and host reboot results. Only sanitized log markers are reproduced; raw logs, node addresses, domains, account details, credentials, instance identifiers and world saves are not published. See the [v1.1.1 release record](docs/v1.1.1-release.md) for artifact provenance and the earlier validation scope.

**Live deployment screenshot (redacted):** The Panel v2.0.0 game console shows an idle server after approximately 25 minutes of uptime, including its resource usage. This is a single observation, not a full-capacity or sustained-load performance result.

![Pterodactyl Panel 2.0 live deployment screenshot (redacted)](docs/assets/panel-2.0-deployment-redacted.webp)

**Validation limits:** The update and validation test used the same Steam Build before and after, so it does not establish cross-version upgrade compatibility. Graceful shutdown still reported `SAVE_STATUS_UNSPECIFIED`; successful subsequent world loading does not independently verify every save operation. Known log messages, including the Benchmark component error, did not block this deployment, but their root cause and long-term effects remain unknown. Backup restoration, dedicated scheduled-task testing, sustained full-capacity loads, ARM64 and other Panel versions were not covered by this live deployment test. These results do not imply zero vulnerabilities or compatibility with every environment.

## Features

| Feature | Description |
|---|---|
| Native install and power operations | Wings installer downloads the game; the runtime supervises actual startup and process shutdown. |
| Game updates and validation | AUTO_UPDATE and VALIDATE control Steam maintenance; staging, asset transactions and recovery protect existing data. |
| Configuration and roles | Name, 1–16 slots, Admin/Friend/Guest/Visitor passwords, difficulty, chat and common multipliers; native JSON file mode. |
| World protection and backups | Update protection archives, preservation of untracked assets, native Panel backups and restore. |
| Scheduled maintenance | Panel schedules support power actions and backups. |
| Portable deployment | Standard PTDL_v2 Egg, dynamic main allocation and normal Wings instance volumes. |

## Quick start

1. Prepare a working Linux x86_64 (amd64) node with Panel, Wings and Docker. See the [official Pterodactyl documentation](https://pterodactyl.io/) if needed.
2. Download the official v1.1.1 Egg from Releases and check its SHA-256. Do not use local-test Eggs in `tools/candidates/` or the frozen source tree.
3. Import the Egg directly on Panel 2.0 (select a Nest on older Panel 1.x), confirm both v1.1.1 GHCR image references, and create a server with a client-reachable UDP query allocation. Leave **Skip Egg Install Script** unchecked.
4. After `B2_INSTALL_READY BUILD_ID=...`, configure the name, slots, role passwords and configuration mode under Startup. Start the server and wait for `B2_READY: HostOnline`.
5. Connect using an actual game client, check role permissions and world persistence, then create a recoverable backup. Validate migration using an isolated copy before replacing an existing server.

Start capacity planning at 3 vCPUs, 6144 MiB RAM and 30000 MiB instance disk; reserve additional physical disk for staging, images and backups. These are recommendations, not runtime gates. Historical Panel: Chinese-localized v1.15.3.0; release-stage live test: Wings v1.13.6 and game build 27235125. See the Panel 2.0 production deployment validation above for the subsequent live test. ARM64, every Panel/Wings combination and sustained full 16-player loads have not been validated.

## Published images

| Role | GHCR reference |
|---|---|
| Runtime | `ghcr.io/kerneli0/enshrouded-philo-b2:v1.1.1` |
| Installer | `ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.1.1` |

The release preserves the tested RC2-F2 images. Their build-time RC2 labels and frozen development source are historical provenance; the public tags are v1.1.1. Manifest digests and matching SBOMs are available in the [release](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1). Runtime is non-root; installer drops privileges to the instance volume owner before SteamCMD runs. v1.1.1 inherits the independent Debian/GE-Proton 11-16 build, updates three OpenSSL packages, fixes managed log retention, bootstrap time limits, lifecycle deadlines and numeric Egg rules, and initializes container identity without baked machine IDs.

## Security and limits

The 2026-12-10 UTC same-database scan reported 3 Critical and 115 High records per image. Six previously reported OpenSSL High records disappeared; eleven fixable D-Bus/glibc High records remain and were explicitly accepted by the maintainer. Review the [release security disclosure](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/RC2-F2-security-review.md) before deployment. Historical scans are not assurances of current security. Game readiness is not a guarantee of public reachability, and a successful process exit does not prove a world was saved.

## Documentation and support

[Pterodactyl 2.0 Stable — Standard Deployment Guide (Chinese / English)](docs/Pterodactyl-2.0-Standard-Deployment-ZH-EN.md) — General native Panel and Wings installation, node setup and basic acceptance testing.

[Deployment (English)](docs/DEPLOYMENT.en.md) · [简体中文](docs/部署指南.md) · [Operations](OPERATIONS.md) · [Validation](VALIDATION.md) · [Security](SECURITY.md) · [SBOM](sbom/README.md) · [Dependencies/build](DEPENDENCIES.md) · [Changelog](CHANGELOG.md) · [Third-party notices](THIRD-PARTY.md)

The deployment guide is available in English and Simplified Chinese; other detailed manuals may be available only in Simplified Chinese. For issues, include the Panel/Wings version, image identity, game build, CPU architecture, reproduction steps and sanitized logs. Never publish passwords, tokens, keys, private host addresses, full configuration or world files.

First-party source is [MIT](LICENSE); third-party components retain their own licenses. Game content is downloaded from Steam and is not redistributed by this project. This is not an official Enshrouded or Pterodactyl product.
