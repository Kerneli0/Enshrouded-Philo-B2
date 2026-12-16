# Pterodactyl 2.0 正式版标准部署指南
# Pterodactyl 2.0 Stable — Standard Deployment Guide

> 社区指南 / Community guide · v1.0 · 2026-12-17  
> 简体中文 / English · 共用命令 / Shared commands

## 1. 适用范围 / Scope

本文介绍全新 Linux 服务器上的 Pterodactyl Panel 2.0 原生安装及 Wings 节点部署。示例采用 Debian 13 amd64、PHP 8.4、Nginx、MariaDB、Redis 和 Docker Engine，Panel 与 Wings 位于同一主机，使用同一 HTTPS 域名。其他受支持系统、多节点和独立域名配置按官方文档调整。

This guide covers a fresh native Pterodactyl Panel 2.0 installation and Wings deployment. The example uses Debian 13 amd64, PHP 8.4, Nginx, MariaDB, Redis and Docker Engine, with Panel and Wings on the same host and HTTPS hostname. Adapt other supported systems, separate hosts and domains using the official documentation.

- Panel: [v2.0.0](https://github.com/pterodactyl/panel/releases/tag/v2.0.0)
- Wings: [v1.13.6](https://github.com/pterodactyl/wings/releases/tag/v1.13.6)（实测示例版本 / tested example version）
- [官方 2.0 文档 / Official 2.0 documentation](https://docs.pterodactyl.io/v2)

本指南不是官方发行文档或升级脚本。已有 1.x 环境请使用[官方升级指南](https://docs.pterodactyl.io/v2/upgrading/upgrading-from-v1)。执行命令需具有 root 权限；示例域名 `panel.example.com` 和密码占位符必须替换。分步骤执行，失败时停止，不覆盖已有应用或数据。

This is an independent community guide, not an official document or upgrade script. Existing 1.x installations should follow the [official upgrade guide](https://docs.pterodactyl.io/v2/upgrading/upgrading-from-v1). Commands require root privileges. Replace the example hostname and password placeholder, run each step separately, and stop on errors. Do not overwrite existing applications or data.

## 2. 环境要求 / Prerequisites

| 组件 / Component | 要求 / Requirement |
|---|---|
| Linux | Supported OS; Debian 13 amd64 in this example |
| PHP | 8.3 / 8.4; CLI, FPM and required extensions |
| Composer | 2.x |
| Database | MariaDB 10.11 / 11 or MySQL 8 / 9 |
| Cache / queue | Redis |
| Web server | Nginx in this example |
| Node | Docker-capable Linux host with sufficient CPU, RAM and disk |

安装前确保系统、SSH、DNS、时间同步、互联网及防火墙工作正常。根据游戏需求预留资源和磁盘空间。本文不负责修复宿主机环境、迁移防火墙或调整内核。详细要求见[官方要求](https://docs.pterodactyl.io/v2/panel/requirements)。

Ensure the operating system, SSH, DNS, time synchronization, internet access and firewall are functional before starting. Reserve capacity for game workloads. Host-specific repairs, firewall migrations and kernel tuning are outside this guide. See the [official requirements](https://docs.pterodactyl.io/v2/panel/requirements).

| 端口 / Port | 用途 / Purpose |
|---|---|
| TCP 80 | HTTP redirect / ACME HTTP-01 when used |
| TCP 443 | Panel HTTPS |
| TCP 8080 | Example Wings HTTPS API / WebSocket |
| TCP 2022 | Example Wings SFTP |
| Game-specific TCP/UDP | Allocations actually required by the selected game |

保留实际 SSH 管理端口。数据库、Redis 不开放公网。Docker 发布端口必须按实际防火墙后端实施访问策略；仅限制宿主 INPUT 不一定足够。按需配置 IPv4/IPv6。参阅 [Docker 防火墙文档](https://docs.docker.com/engine/network/packet-filtering-firewalls/)。

Keep the actual SSH management port accessible. Do not expose the database or Redis to the internet. Apply access policy to Docker-published ports using the actual firewall backend, not INPUT alone. Configure IPv4/IPv6 as needed. See [Docker firewall documentation](https://docs.docker.com/engine/network/packet-filtering-firewalls/).

## 3. 安装基础依赖 / Install dependencies

Debian 13 示例直接使用发行版提供的 PHP 8.4 和 Composer 2；其他系统按[官方原生安装指南](https://docs.pterodactyl.io/v2/panel/getting-started)选择依赖。

This Debian 13 example uses distribution-provided PHP 8.4 and Composer 2. For other distributions, select the appropriate dependencies in the [official native installation guide](https://docs.pterodactyl.io/v2/panel/getting-started).

```bash
apt update
apt install ca-certificates curl tar unzip cron nginx mariadb-server redis-server composer \
  php8.4-cli php8.4-common php8.4-fpm php8.4-gd php8.4-mysql \
  php8.4-mbstring php8.4-bcmath php8.4-xml php8.4-curl php8.4-zip php8.4-intl
systemctl enable --now nginx mariadb redis-server php8.4-fpm cron
php -v
composer --version
redis-cli ping
```

## 4. 安装 Docker / Install Docker

在 Wings 所在主机按 [Docker 官方 Debian 安装指南](https://docs.docker.com/engine/install/debian/) 配置官方 APT 仓库并安装 Docker Engine。已有正常引擎无需重复安装。不要关闭 Docker 自身的网络规则管理。

On the Wings host, configure the official APT repository and install Docker Engine using the [Docker Debian installation guide](https://docs.docker.com/engine/install/debian/). Reuse a working engine; do not disable Docker's own network rule management.

```bash
# After configuring the official Docker repository / 配置官方软件源后执行
apt install docker-ce docker-ce-cli containerd.io
systemctl enable --now docker
docker version
```

## 5. 安装 Panel / Install the Panel

### 5.1 下载正式发行包 / Download the stable release

仅用于空目录的新安装。通过官方发行页核对来源和可用的校验信息。 / Fresh installation in an empty directory only. Verify provenance and any available checksums against the official release.

```bash
(
  set -e
  install -d /var/www/pterodactyl
  cd /var/www/pterodactyl
  test -z "$(find . -mindepth 1 -maxdepth 1 -print -quit)"
  archive=$(mktemp)
  trap 'rm -f "$archive"' EXIT
  curl -fL -o "$archive" https://github.com/pterodactyl/panel/releases/download/v2.0.0/panel.tar.gz
  tar -xzf "$archive"
  install -m 0600 .env.example .env
  COMPOSER_ALLOW_SUPERUSER=1 composer install --no-dev --optimize-autoloader
  COMPOSER_ALLOW_SUPERUSER=1 composer check-platform-reqs --no-dev
  php artisan key:generate --force
)
```

### 5.2 数据库 / Database

在本机 MariaDB 管理终端创建专用数据库和用户。密码在本地填写，不公开。 / Create a dedicated database and account in the local MariaDB console. Enter a unique secret privately.

```bash
MYSQL_HISTFILE=/dev/null mariadb
```

```sql
CREATE DATABASE panel CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'pterodactyl'@'127.0.0.1' IDENTIFIED BY 'REPLACE_WITH_UNIQUE_SECRET';
GRANT ALL PRIVILEGES ON panel.* TO 'pterodactyl'@'127.0.0.1' WITH GRANT OPTION;
EXIT;
```

### 5.3 应用初始化 / Application setup

按交互提示填写最终 HTTPS URL、时区、Redis 缓存/会话/队列、数据库 `127.0.0.1` 及 SMTP（按实际可用服务）。首个用户设为管理员。 / Enter the final HTTPS URL, timezone, Redis cache/session/queue, local database and actual SMTP settings in the prompts. Create the first user as an administrator.

```bash
cd /var/www/pterodactyl
php artisan p:environment:setup
php artisan p:environment:database
php artisan p:environment:mail
php artisan migrate --seed --force
php artisan p:user:make
chown -R www-data:www-data /var/www/pterodactyl
chmod 0600 .env
```

确认 `APP_ENV=production`、`APP_DEBUG=false`。安全备份 `.env` 和原始 `APP_KEY`，不要对现有面板重新生成密钥。 / Confirm production mode with debugging disabled. Securely back up `.env` and the original `APP_KEY`; never regenerate the key on an existing Panel.

### 5.4 队列与计划任务 / Queue and scheduler

创建 / Create `/etc/systemd/system/pteroq.service`:

```ini
[Unit]
Description=Pterodactyl Queue Worker
After=redis-server.service mariadb.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/pterodactyl
ExecStart=/usr/bin/php /var/www/pterodactyl/artisan queue:work --queue=high,standard,low --sleep=3 --tries=3
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
```

创建 / Create `/etc/cron.d/pterodactyl` (root:root, 0644):

```cron
* * * * * www-data /usr/bin/php /var/www/pterodactyl/artisan schedule:run >/dev/null 2>&1
```

仅保留一份调度配置，不再添加重复 crontab。 / Use only one scheduler entry; do not duplicate it in another crontab.

```bash
systemctl daemon-reload
systemctl enable --now pteroq cron
systemctl is-active pteroq cron redis-server mariadb
```

## 6. HTTPS 与 Web 服务 / HTTPS and web server

为实际域名配置 DNS。先按[官方证书指南](https://docs.pterodactyl.io/v2/guides/tutorials/ssl-certificates)签发证书，再启用 HTTPS 站点。HTTP-01 需要可访问的 TCP 80 和正确的验证路由；也可使用 DNS-01。同机同域名可共享证书；独立节点需要匹配自己域名的证书。

Configure DNS for your actual hostname. Obtain certificates using the [official certificate guide](https://docs.pterodactyl.io/v2/guides/tutorials/ssl-certificates) before enabling HTTPS. HTTP-01 requires reachable TCP 80 and correct challenge routing; DNS-01 is an alternative. Co-located Panel and Wings may share a hostname and certificate; separate nodes need matching certificates.

在 [2.0 Web 服务器配置](https://docs.pterodactyl.io/v2/panel/webserver-configuration) 选择 NGINX、PHP 8.4、HTTPS，并填写实际域名和安装目录。将生成配置写入 `/etc/nginx/sites-available/pterodactyl.conf`，确认 PHP-FPM socket 和证书路径正确。保留 2.0 的 `/assets/` 静态资源配置。

In the [2.0 web server configuration](https://docs.pterodactyl.io/v2/panel/webserver-configuration), select NGINX, PHP 8.4 and HTTPS, enter the real hostname and installation path, and save the generated configuration to `/etc/nginx/sites-available/pterodactyl.conf`. Check the PHP-FPM socket and certificate paths. Retain the 2.0 `/assets/` configuration.

```bash
# Fresh site only / 仅在新站点执行
ln -s /etc/nginx/sites-available/pterodactyl.conf /etc/nginx/sites-enabled/pterodactyl.conf
# Remove the default site symlink only if unused / 仅在默认站点无用途时删除其链接
# unlink /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

访问 HTTPS 域名，使用管理员账号登录。反向代理、Cloudflare 等均为可选配置，不是部署前提；使用时按[官方额外配置](https://docs.pterodactyl.io/v2/panel/additional-configuration)处理代理信任和 TLS。

Open the HTTPS hostname and sign in as administrator. Reverse proxies and Cloudflare are optional; if used, configure trusted proxies and TLS according to the [official additional configuration guide](https://docs.pterodactyl.io/v2/panel/additional-configuration).

## 7. 安装 Wings 并创建节点 / Install Wings and create a node

Panel 2.0 使用 Wings。以下固定为实测 amd64 版本 v1.13.6，不代表唯一支持版本；其他架构及版本见[官方 Wings 安装指南](https://docs.pterodactyl.io/v2/wings/installing)。

Panel 2.0 uses Wings. This example pins the tested amd64 v1.13.6 release, not the only supported version. See the [official Wings installation guide](https://docs.pterodactyl.io/v2/wings/installing) for other architectures and versions.

```bash
(
  set -e
  test "$(uname -m)" = x86_64
  test ! -e /usr/local/bin/wings
  install -d -m 0700 /etc/pterodactyl
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  curl -fL -o "$tmp" https://github.com/pterodactyl/wings/releases/download/v1.13.6/wings_linux_amd64
  printf '%s  %s\n' 'ce89437f232227cb7a5939e37babbdf4ec320f4b78a096ba1805840579a27ef3' "$tmp" | sha256sum -c -
  install -m 0755 "$tmp" /usr/local/bin/wings
)
wings --version
```

在管理后台 / In the admin interface:

1. 创建所需位置（Location，如界面要求）及节点（Nodes → New node）。 / Create a location if required and a node under Nodes → New node.
2. 设置实际 FQDN、HTTPS、Wings API 与 SFTP 端口、资源容量及代理选项。 / Set the actual FQDN, HTTPS, API and SFTP ports, resource capacity and proxy options.
3. 在 Configuration 页复制面板生成的 YAML 至 `/etc/pterodactyl/config.yml`，确认 Panel URL、证书路径及端口。不要公开节点令牌或配置。 / Copy the generated YAML to `/etc/pterodactyl/config.yml`; confirm the Panel URL, certificate paths and ports. Keep node tokens and configuration private.

创建 / Create `/etc/systemd/system/wings.service`:

```ini
[Unit]
Description=Pterodactyl Wings Daemon
After=docker.service
Requires=docker.service
PartOf=docker.service
StartLimitIntervalSec=180
StartLimitBurst=30

[Service]
User=root
WorkingDirectory=/etc/pterodactyl
LimitNOFILE=4096
PIDFile=/run/wings/daemon.pid
ExecStart=/usr/local/bin/wings
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
```

```bash
chmod 0600 /etc/pterodactyl/config.yml
systemctl daemon-reload
systemctl enable --now wings
systemctl is-active wings docker
```

在节点 Allocation 页添加真实接口地址（NAT 环境使用节点内部地址）和所需游戏端口。确认节点 Online。 / In the node's Allocation tab, add the actual interface address (internal address for NAT) and required game ports. Confirm the node is Online.

## 8. 创建游戏服务器 / Create a game server

1. 从[社区 Egg 目录](https://eggs.pterodactyl.io/)选择或导入适合游戏的正式 Egg。 / Select or import the appropriate stable Egg from the [community catalog](https://eggs.pterodactyl.io/).
2. 创建实例，选择节点、Egg、主分配、资源限制及备份配额。 / Create an instance with the node, Egg, primary allocation, resource limits and backup allowance.
3. 填写游戏所需变量，使用原生安装流程，不跳过必要安装脚本。 / Set required game variables and use the native installation workflow without skipping required install scripts.
4. 安装完成后启动实例，查看控制台，并使用实际游戏客户端连接。 / Start after installation, review the console and connect using the actual game client.

游戏专用配置、端口协议和兼容性要求由对应 Egg 文档决定，不属于通用面板安装要求。 / Game-specific configuration, protocols and compatibility belong to the selected Egg's documentation, not the generic Panel installation.

## 9. 验收与基本维护 / Acceptance and basic maintenance

```bash
systemctl is-active nginx php8.4-fpm mariadb redis-server cron pteroq docker wings
systemctl --failed
nginx -t
```

确认 HTTPS 登录、节点在线、控制台及 SFTP（按需）、实例安装、启停、重启和真实客户端连接。设置必要的账户安全、证书自动续期及部署钩子（Nginx 重载、Wings 在合适窗口重启）；核对实际日志轮换、备份和磁盘余量。重要数据和原始 APP_KEY 应保存在独立存储中，恢复应在隔离环境验证。

Verify HTTPS login, node connectivity, console and SFTP as needed, instance installation, power operations and an actual client connection. Configure account security, certificate renewal and deployment hooks (reload Nginx and restart Wings in an appropriate window); review effective log rotation, backups and free disk capacity. Store critical data and the original APP_KEY separately, and validate restoration in an isolated environment.

如遇面板或 Wings 的通用故障，查阅[官方故障排查文档](https://docs.pterodactyl.io/v2/panel/troubleshooting)。宿主机和游戏特定问题按对应环境及应用文档处理。本指南不包含个人部署事故、私有参数或非必要系统优化。

For general Panel or Wings issues, consult the [official troubleshooting documentation](https://docs.pterodactyl.io/v2/panel/troubleshooting). Handle host- and game-specific issues using the appropriate environment and application documentation. This guide excludes private deployment incidents, private parameters and unnecessary host optimizations.

---

参考依据 / References: [Panel requirements](https://docs.pterodactyl.io/v2/panel/requirements) · [Native installation](https://docs.pterodactyl.io/v2/panel/getting-started) · [Web server](https://docs.pterodactyl.io/v2/panel/webserver-configuration) · [TLS](https://docs.pterodactyl.io/v2/guides/tutorials/ssl-certificates) · [Wings](https://docs.pterodactyl.io/v2/wings/installing) · [Docker](https://docs.docker.com/engine/install/debian/)

说明 / Note: 依据官方 2.0 文档及既有实机部署经验整理；本文的示例组合未在另一台全新主机逐条复跑。 / Prepared from official 2.0 documentation and prior live deployment experience; this exact guide has not been rerun line by line on a separate fresh host.
