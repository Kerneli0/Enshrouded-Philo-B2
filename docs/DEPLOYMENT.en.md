# Philo-B2 v1.1.1 · Stable Release Deployment Guide

[简体中文](部署指南.md) · **English**

For Linux amd64 nodes with a working Pterodactyl Panel, Wings and Docker installation. Follow the pre-deployment checks, implementation and acceptance steps in order; stop if a preceding stage fails. Menu names vary with the Panel version and localization.

> Stable release: v1.1.1. Historical test: Chinese-localized Panel v1.15.3.0; subsequent production deployment: Panel v2.0.0 and Wings v1.13.6 (2026-12-17). See the [production validation record](../README.en.md#pterodactyl-panel-20-production-deployment-validation). Ordinary server owners only need Panel access; node SSH checks are the administrator's responsibility. Existing server owners should first read the [migration and rollback guidance](../OPERATIONS.md) (Chinese).

## D0 · Pre-deployment checks (administrator)

**Objective:** Confirm node readiness, resources, network connectivity and backup capacity to avoid architecture, download, disk and port configuration errors.

| Item | Recommendation or requirement |
|---|---|
| Operating system and architecture | Linux x86_64 / amd64 |
| Panel / Wings / Docker | Installed and communicating normally; if not installed, see the [standard Panel 2.0 deployment guide](Pterodactyl-2.0-Standard-Deployment-ZH-EN.md) or [official documentation](https://pterodactyl.io/) |
| CPU | Start at 300% (normally an allowance equivalent to three logical CPU cores) |
| Memory | Start at 6144 MiB; reserve resources for the host, Panel and other services |
| Instance disk | Start at 30000 MiB; adjust for world size, game files and maintenance |
| Host disk space | Sufficient actual free space for Docker images, instance volumes, game staging and backups |
| Primary allocation | An unused UDP query port reachable by clients; commonly 15637, according to the actual allocation |
| Network | The node can access GHCR; installation and update containers can access SteamCMD and Steam content networks |
| Backups | Consider an allowance of three or more as a starting point, subject to storage capacity; prepare separate storage |

Optional read-only node checks (Ubuntu/Debian Bash; adjust data paths for other nodes; check the backups directory only if using a local backup backend and the directory exists):

```bash
uname -m
sudo docker info --format '{{.OSType}}/{{.Architecture}}'
sudo df -h /var/lib/pterodactyl/volumes
sudo df -h /var/lib/pterodactyl/backups
```

Confirm that the allocated UDP port is permitted by the provider firewall, node firewall and NAT. Use correct A/AAAA DNS records; an ordinary HTTP proxy cannot forward game UDP traffic. Do not disable the entire firewall or switch Wings containers to host networking just to install the game. Panel quotas do not establish actual available disk space.

**Acceptance:** Wings is online, the architecture is correct, and resources and the public primary allocation are ready.

## D1 · Download and verify the stable Egg (administrator)

Obtain these files from the [v1.1.1 stable release](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1):

- [Philo-B2-v1.1.1-egg.json](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/Philo-B2-v1.1.1-egg.json)
- [SHA256SUMS](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/SHA256SUMS)

Do not use `tools/candidates/Philo-B2-v1.1.1-rc2-egg.json` on main or the similarly named candidate Egg in the frozen build source as a production Egg. Stable Egg SHA-256:

```text
e5b447f460ceb427b1f05c94c95a6acfc8952c609a1b394393269f2a153d898d
```

Windows PowerShell (in the download directory):

```powershell
$expected = 'e5b447f460ceb427b1f05c94c95a6acfc8952c609a1b394393269f2a153d898d'
$actual = (Get-FileHash -LiteralPath '.\Philo-B2-v1.1.1-egg.json' -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) { throw 'Egg SHA-256 mismatch' }
'EGG_SHA256_OK'
```

Linux Bash (in the download directory):

```bash
printf '%s  %s\n' \
  'e5b447f460ceb427b1f05c94c95a6acfc8952c609a1b394393269f2a153d898d' \
  'Philo-B2-v1.1.1-egg.json' | sha256sum --check --strict
```

Published image identities:

| Role | Image tag | Manifest SHA-256 |
|---|---|---|
| Runtime | `ghcr.io/kerneli0/enshrouded-philo-b2:v1.1.1` | `sha256:07e2918acb329e5415688f864a6dad49bee8fd8749196f6ff86b8286e987721c` |
| Installer | `ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.1.1` | `sha256:b94cd7cdb292cc5c685b449bf01f109c2b1c1f8dfb0fd12672eba89e052bb493` |

Wings pulls images during normal installation. Ordinary server owners do not need to run Docker commands manually. Administrators who want independent verification may run the following on an isolated test node with adequate network access and image storage:

```bash
set -e
runtime='ghcr.io/kerneli0/enshrouded-philo-b2:v1.1.1'
installer='ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.1.1'
sudo docker pull --platform linux/amd64 "$runtime"
sudo docker pull --platform linux/amd64 "$installer"
sudo docker image inspect --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}' "$runtime" "$installer"
```

Both images should report `linux/amd64`, and each RepoDigests value should contain the corresponding digest above. If they differ, stop and check the release. Do not substitute a latest tag or a local RC2 tag. The internal RC2 identity is intentional historical provenance of the frozen release images; verify the public digests.

**Security review:** Read the [release risk disclosure](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/RC2-F2-security-review.md) and [security notes](../SECURITY.md). The 2026-12-10 UTC scan reported 3 Critical and 115 High records, including 11 fixable High records involving D-Bus/glibc. The maintainer accepted the remaining risks. Deployers must make their own assessment.

**Acceptance:** The Egg checksum, both image references and published digests match.

## D2 · Import the Egg (administrator)

1. Sign in to the administration area. On Panel 2.0, use the Eggs section to import the verified JSON file directly. A Nest is not required.
2. On older Panel 1.x versions, select a suitable Nest, or create one named `Enshrouded` with a description such as "Enshrouded dedicated server". Avoid version-number punctuation if rejected by the Panel.
3. Import the JSON verified in D1. If an older Panel reports `import to nest`, ensure a destination Nest is selected.
4. Open the imported Egg and verify:

| Panel field | Stable value |
|---|---|
| Egg name | 雾锁王国 · Philo-B2 v1.1.1 |
| Docker image | `ghcr.io/kerneli0/enshrouded-philo-b2:v1.1.1` |
| Startup command | `/usr/bin/python3 -I -B /opt/b2/supervisor.py` |
| Startup readiness | `B2_READY: HostOnline` |
| Stop command | `^C` |
| Installation script container | `ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.1.1` |
| Installation script | Egg-provided `exec /opt/b2/install.sh`; do not rewrite |
| Variables | 27; App ID 2278520 and Windows installation 1 are fixed hidden values |

If an older Egg exists, import the new Egg separately instead of overwriting one still in use. Do not change the startup command, stop command, App ID or image entrypoint.

**Acceptance:** The stable Egg is imported; both images and startup/shutdown settings match.

## D3 · Create the server and install automatically (administrator)

Open the administration area's server creation page and configure:

| Setting | Example or requirement |
|---|---|
| Server name | Custom Panel display name, e.g. `Enshrouded-01` |
| Owner | Authorized server owner account |
| Node | A node verified in D0 |
| Default allocation | Prepared public primary allocation for the UDP query port |
| CPU limit | Start at 300%; adjust for resources |
| Memory | Start at 6144 MiB |
| Disk | Start at 30000 MiB; also check actual host space |
| Swap / I/O | Follow the node's management policy; no additional project-specific hard requirement |
| Databases / additional allocations | As needed; not required by this project |
| Backup allowance | Start at three if capacity permits |
| Egg (Nest on older Panel 1.x) | 雾锁王国 · Philo-B2 v1.1.1; Enshrouded Nest only if required by the Panel version |
| Docker image | Stable v1.1.1 runtime |
| Skip installation script | **Unchecked** |
| Start after installation | Prefer disabled until startup settings have been checked |

Submit server creation and allow the Wings installer to finish. Installation time depends on Steam connectivity and resources. Do not repeatedly reinstall, force a startup or delete the server while installation is underway.

Expected installation success marker:

```text
B2_INSTALL_READY BUILD_ID=...
```

The actual build depends on the Steam public branch and need not equal the historical test build. If installation fails, review the installation log and the capacity checks in D0. See [troubleshooting](../OPERATIONS.md) (Chinese).

**Acceptance:** Installation succeeds, the server is no longer marked as installing, and the actual build can be recorded.

## D4 · Initial configuration (server owner)

Open the server's Startup page:

| Startup setting | Environment variable | Initial recommendation |
|---|---|---|
| Server name | SRV_NAME | Custom in-game name or inherit |
| Maximum players | MAX_PLAYERS | Actual expected player count, e.g. 6; inherit preserves the original value |
| Admin password | SRV_PW | Unique non-numeric-only password or inherit |
| Friend password | SRV_PW2 | Same rule; all four passwords must differ |
| Guest password | SRV_PW3 | Same rule |
| Visitor password | SRV_PW4 | Same rule |
| Configuration mode | B2_CONFIG_MODE | panel |
| Automatic updates at startup | AUTO_UPDATE | 0 (enable during maintenance as needed) |
| Game file validation | VALIDATE | 0 (enable during maintenance as needed) |
| Difficulty and multipliers | See operations manual | Initially inherit; adjust as needed |

The default configuration for a fresh instance generates random passwords for the four roles. When using inherit, authorized owners may view them under `userGroups` in `enshrouded_server.json` through the Files page. Do not accidentally overwrite passwords for an existing world. Passwords are not public configuration; never copy them into the console or support attachments.

**Acceptance:** Variables save successfully with valid values and the intended configuration mode. Preserve the Steam App ID and Windows installation defaults.

## D5 · Startup and first client connection (server owner)

1. Open Console and start the server. Initial Proton setup may take longer.
2. After `B2_INSTALL_OK BUILD_ID=...` and `B2_READY: HostOnline`, confirm the Panel status.
3. Add or search for the actual public address and primary query port in the in-game server browser; join using the appropriate role password. If the server is not listed, refresh or check Steam favorites and network connectivity. A green Panel status alone does not prove public client connectivity.
4. Check role permissions in the game, place a recognizable world marker and exit the client normally.
5. Stop the server through the Panel and wait for lifecycle completion; record `B2_LIFECYCLE_END`. Start again, reconnect and confirm the world marker persists. Do not claim a successful save after a timeout or forced termination.

**Acceptance:** Actual client connection, role behavior and world reload pass. Console readiness is not a substitute for connection testing.

## D6 · Backup and basic maintenance validation (server owner / administrator)

1. Stop normally, open Backups and create a backup without excluding necessary world and configuration files. Wait for success and, where possible, save a downloaded copy to separate storage.
2. Start and check connectivity. Use the operations manual to test Panel restart, scheduled tasks, update/validation and backup restoration as required. Prefer restoration on an isolated copy; never overwrite the only live world for testing.
3. Record game build, configuration mode, world marker and backup identity before and after maintenance. A cross-build upgrade requires observing two actual builds on the same instance; same-build validation is not a cross-version upgrade test.

### Initial deployment acceptance checklist

| Validation item | Pass condition | Site record |
|---|---|---|
| Egg and images | Stable versions and verification match | Pending |
| Automatic installation | Installation success and build log | Pending |
| Panel start, stop and restart | Normal status and actual client connectivity | Pending |
| Four roles | Correct passwords and expected permissions; wrong passwords rejected when testing non-public roles | Pending |
| World persistence | Marker remains after stop and restart | Pending |
| Native backup | Success and an independent recovery point are available | Pending |
| Scheduled tasks | Immediate or scheduled execution behaves as expected | Pending |
| Updates and validation | Tested as required by maintenance needs; build recorded | Pending |
| Backup restoration | Actual reload and connection on an isolated copy | Pending |

**Acceptance conclusion:** Offer long-term service after all required items pass. Retain sanitized evidence; do not publish real domains, IP addresses, accounts, keys, passwords or world saves in public support requests. For complete maintenance, migration and rollback guidance, see the [operations manual](../OPERATIONS.md) (Chinese).
