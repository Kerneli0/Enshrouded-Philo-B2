# Philo-B2 · Enshrouded Dedicated Server

[简体中文](README.md) · **English**

Philo-B2 provides a Pterodactyl Egg and Linux amd64 container images for Enshrouded dedicated servers. Import the Egg to install, operate, and maintain a server from the panel. It supports fresh installs and migrations of existing worlds.

[Download the v1.1.0 Egg and release assets](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.0) · [v1.1.0 deployment guide (Chinese)](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/Philo-B2-v1.1.0-deployment-zh-CN.md) · [v1.0.2 deployment guide (Chinese)](https://github.com/Kerneli0/Enshrouded-Philo-B2/blob/v1.0.2/docs/部署指南.md) · [Operations guide (Chinese)](OPERATIONS.md)

## Features

| Feature | How it works in Pterodactyl |
| --- | --- |
| Automated installation and startup | Wings runs the installer image to install the dedicated server through SteamCMD. The runtime image starts the game with Proton and shows readiness and shutdown events in the panel. |
| Updates and file validation | Enable automatic updates and game file validation in **Startup** as needed. The maintenance flow protects the existing world and configuration. |
| Four roles and native configuration | Set the server name, player limit, and four role passwords in **Startup**, or select file mode to manage the native JSON. |
| Backups, restores, and scheduled restarts | Use Pterodactyl’s built-in backups and schedules. Test migrations and rollbacks on a copy of an existing world. |

## Quick start

1. Prepare a Linux x86_64 (amd64) node with Pterodactyl Panel, Wings, and Docker. Assign a UDP query port reachable by game clients.
2. Select a stable version in [Releases](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases). Download its Egg and verify its SHA-256 and the two image references against the release page.
3. Import the Egg under **Nests** in the admin panel. Create a server under **Servers** and leave **Skip Egg Install Script** unchecked. When installation finishes, configure the server name, player limit, and roles under **Startup**.
4. Start the server from **Console**. After `B2_READY: HostOnline`, join from the game client to verify connectivity.

## Container images

| Role | GHCR repository |
| --- | --- |
| Runtime · Runs the game | `ghcr.io/kerneli0/enshrouded-philo-b2` |
| Installer · Installation and reinstallation | `ghcr.io/kerneli0/enshrouded-philo-b2-installer` |

Use the same release tag for both images. The runtime image runs the game as a non-root user. The v1.1.0 build uses official Debian and a pinned GE-Proton build, with both image targets maintained in this project. Release assets include the versioned Egg, source code, checksums, security disclosures, and corresponding third-party source archives.

## Documentation and support

- [Dependencies and build](DEPENDENCIES.md) · [Validation](VALIDATION.md) · [Security](SECURITY.md) · [Third-party software and licenses](THIRD-PARTY.md)
- Include your Panel and Wings versions, the game build ID, CPU architecture, and redacted logs when [opening an issue](https://github.com/Kerneli0/Enshrouded-Philo-B2/issues).
- Project source is licensed under [MIT](LICENSE). Third-party components retain their upstream licenses. SteamCMD downloads game content from Steam. Philo-B2 is a community project.
