# Philo-B2 · 雾锁王国专用服务器

**简体中文** · [English](README.en.md)

Philo-B2 为 Pterodactyl（翼龙面板）提供《雾锁王国》（Enshrouded）的 Egg 和 Linux amd64 容器镜像。导入 Egg 即可通过面板安装、运行和维护专用服务器，适用于新装和已有世界的迁移。

[下载 v1.1.0 Egg 与发行附件](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.0) · [v1.1.0 部署指南](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/Philo-B2-v1.1.0-deployment-zh-CN.md) · [v1.0.2 部署指南](https://github.com/Kerneli0/Enshrouded-Philo-B2/blob/v1.0.2/docs/部署指南.md) · [维护手册](OPERATIONS.md)

## 能做什么

| 功能 | 在翼龙中如何使用 |
| --- | --- |
| 自动安装与运行 | Wings 调用安装镜像，从 SteamCMD 安装专用服务器。运行镜像通过 Proton 启动游戏，面板显示就绪及停机日志。 |
| 自动更新和文件校验 | 在「启动」里按需启用「启动时自动更新」和「校验游戏文件」。维护流程保护现有世界和配置。 |
| 四角色及原生配置 | 在「启动」调整服名、人数和四角色密码，或切换到文件模式维护原生 JSON。 |
| 备份、恢复及计划重启 | 使用翼龙自带的「备份」和「计划任务」。已有世界可先用副本验证迁移和回退。 |

## 快速开始

1. 准备 Linux x86_64（amd64）节点，确认 Pterodactyl Panel、Wings 和 Docker 可用。分配游戏客户端可访问的 UDP 查询端口。
2. 从 [Releases](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases) 选择正式版本，下载该版本的 Egg，并按发行页核对 SHA-256 与两张镜像引用。
3. 在管理后台「预设组」导入 Egg，再到「服务器」新建实例。「跳过安装脚本」保持未选。安装完成后在「启动」设置名称、人数和角色权限。
4. 在「控制台」开机。出现 `B2_READY: HostOnline` 后，从游戏客户端确认可加入。

## 两张镜像

| 用途 | GHCR 仓库 |
| --- | --- |
| Runtime · 日常运行 | `ghcr.io/kerneli0/enshrouded-philo-b2` |
| Installer · 初装与重装 | `ghcr.io/kerneli0/enshrouded-philo-b2-installer` |

两张镜像使用同一发行版本的标签。运行镜像以非 root 用户启动游戏。v1.1.0 的构建以官方 Debian 和锁定的 GE-Proton 为基础，项目自有构建流程提供双镜像。发行附件提供版本化 Egg、源码、校验清单、安全披露和对应的第三方源码。

## 文档与反馈

- [依赖与构建](DEPENDENCIES.md) · [验证说明](VALIDATION.md) · [安全报告](SECURITY.md) · [第三方组件与许可](THIRD-PARTY.md)
- [提交问题](https://github.com/Kerneli0/Enshrouded-Philo-B2/issues)时请附 Panel/Wings 版本、游戏 build ID、CPU 架构与脱敏日志。
- 项目源码采用 [MIT](LICENSE)。第三方组件各自适用上游许可。SteamCMD 从 Steam 下载游戏内容。本项目为社区项目。
