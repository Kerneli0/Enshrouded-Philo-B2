# Philo-B2 · 雾锁王国专用服务器 Egg

**简体中文** · [English](README.en.md)

**正式版本：v1.1.1｜平台：Pterodactyl（翼龙面板）/ Wings｜架构：Linux amd64｜原创源码：MIT**

Philo-B2 是面向《雾锁王国》（Enshrouded）专用服务器的独立社区 Egg 与双镜像项目。它保留翼龙面板原生安装、启停和维护方式，使用 GE-Proton 运行 Windows 专用服务器，并通过 SteamCMD 下载游戏；无需自行维护 Wine、SteamCMD 或专用宿主协调器。

[正式发行与下载](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1) · [正式 Egg](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/Philo-B2-v1.1.1-egg.json) · [部署指南](docs/部署指南.md)（[English](docs/DEPLOYMENT.en.md)） · [维护手册](OPERATIONS.md) · [校验清单](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/SHA256SUMS)

正式 Egg 的[仓库镜像副本](Philo-B2-v1.1.1-egg.json)与 Release 字节一致；优先从正式发行页下载并核对 SHA-256。

> 正式镜像沿用 RC2-F2 已验收制品；内部版本仍为 RC2。根目录仅提供正式 Egg；开发候选 Egg 位于 `tools/candidates/`，历史测试样本位于 `tests/fixtures/eggs/`，均不用于普通部署。发行范围见 [v1.1.1 发行记录](docs/v1.1.1-release.md)。

## Pterodactyl Panel 2.0 正式部署验收

**2026-12-17（北京时间）：Philo-B2 v1.1.1 已在 Pterodactyl Panel v2.0.0 正式版完成从全新部署到实际游戏运行的验收。**

实测环境：Debian 13（Linux amd64）/ Docker Engine 29.10.2 / [Panel v2.0.0](https://github.com/pterodactyl/panel/releases/tag/v2.0.0) / Wings v1.13.6 / [Philo-B2 v1.1.1 正式 Egg 与双镜像](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1) / Steam 公开分支 Build 27410843。使用正式发行制品及面板原生安装和管理流程，无需修改 B2 发行源码或镜像。

| 验收项目 | 实际结果与证据 |
|---|---|
| Egg 导入、实例创建与全新安装 | 通过；面板原生安装成功，正式运行镜像正常启动 |
| 自动更新与文件校验 | 通过；SteamCMD 刷新元数据重试后成功，`B2_INSTALL_OK BUILD_ID=27410843` |
| 启动与世界加载 | 通过；`B2_READY: HostOnline`、`Savegame deserialization`，游戏从 `LoadEcsScene` 进入 `Run` |
| 实际客户端联机及权限 | 通过；维护者确认实际进入游戏世界、Admin / Friend / Guest / Visitor 四组权限密码及 Custom 难度配置正常 |
| 正常停止与进程清退 | 通过；`B2_NO_LIVE_RESIDUAL_PROCESSES`、`outcome=STOPPED_DRAINED`、`exit=0`，面板恢复 Offline |
| 再次启动及重启 | 通过；关闭自动更新与校验后正常启动、重启，世界及自定义设置正常加载 |
| 宿主机重启后的业务恢复 | 通过；Panel、Wings、Docker 等关键服务恢复正常，随后由面板完成游戏启动及实际联机验收 |

**证据说明：** 本记录为正式版发布后的维护者生产环境实机验收，依据实际安装/启动日志、面板状态、游戏客户端测试和宿主机重启结果；表中仅摘录脱敏关键标记，不公开原始日志、节点地址、域名、账号、凭据、实例标识或存档。发行身份及此前验证范围见 [v1.1.1 发行记录](docs/v1.1.1-release.md)。

**实机运行截图（脱敏）**：Panel v2.0.0 游戏控制台空服运行约 25 分钟时的状态与资源占用，仅代表该次采样，不作为满员或长期负载性能结论。

![Pterodactyl Panel 2.0 实机运行截图（脱敏）](docs/assets/panel-2.0-deployment-redacted.webp)

**验收边界：** 本次更新与校验前后为同一 Steam Build，不代表跨版本升级已验证；正常停服日志仍报告 `SAVE_STATUS_UNSPECIFIED`，后续世界成功加载不等于每次存档写入均已独立验证。已知 Benchmark 组件错误等日志未阻断本次业务，根因及长期影响仍未知。备份恢复、计划任务专项、满员长期负载、ARM64 与其他面板版本未在本次实机验收中覆盖；不代表零漏洞或对所有环境的兼容性保证。

## 主要功能

| 功能 | 说明 |
|---|---|
| 面板原生安装 | 导入正式 Egg，Wings 调用 installer 自动下载 Steam Windows 专用服 |
| 正常启动、停止及重启 | 真实游戏就绪日志、信号处理、剩余进程检查 |
| 更新与文件校验 | 通过 AUTO_UPDATE / VALIDATE 控制维护；暂存、校验、事务恢复 |
| 四角色密码 | Admin、Friend、Guest、Visitor，支持继承或显式修改 |
| 游戏配置 | 名称、1–16 人、难度、聊天和常用倍率；支持原生 JSON 文件模式 |
| 世界保护 | 更新前保护配置及世界；保留未登记资产、恢复未完成交换 |
| 备份与恢复 | 使用面板原生备份，恢复后以游戏内世界复核为准 |
| 计划任务 | 面板原生定时重启、停服和备份 |
| 通用部署 | 不绑定指定节点、域名、实例 ID、私人授权或额外宿主协调器 |

## v1.1.1 主要变化

- OpenSSL 三包升级至 3.5.10-1~deb13u1；修正日志轮换、下载时限、停止期限及 11 项面板数值规则。
- Machine-ID 使用 Wings 只读注入或容器临时备用身份；同层清理安装日志和旧 debconf 副本。

### 继承的 v1.1.0 基础

- 不再以第三方社区运行镜像为基础：采用官方 Debian 基础镜像、精确依赖锁表及 GE-Proton 11-16，自有构建流程生成两张镜像。
- 加强旧 Steam SDK 链接迁移、保存/日志目录大小写路径保护、资产交换恢复及实际镜像与扫描证据绑定。
- v1.1.0 完成 A2/A3/A4 历史验收；本轮 RC2-F2 完成独立构建、纯净度及定向实机验收；保留已知安全风险与未实测范围，不宣称零漏洞或覆盖全部环境。

## 快速开始

1. 准备已正常工作的 Linux amd64 节点、Panel、Wings、Docker，以及客户端可访问的 UDP 查询端口。未部署翼龙时先参考 [Pterodactyl 官方文档](https://pterodactyl.io/)。
2. 下载 Release 中的 `Philo-B2-v1.1.1-egg.json`，按 [部署指南](docs/部署指南.md) 核对 SHA-256。不要使用 `tools/candidates/` 中的开发候选 Egg。
3. 管理后台导入 Egg（Panel 2.0 直接导入，旧版 1.x 选择预设组）；核对 runtime 与 installer 均为 v1.1.1。创建服务器，配置主分配、资源与备份配额，不勾选「跳过安装脚本」。
4. 安装日志出现 `B2_INSTALL_READY BUILD_ID=...` 后，进入「启动」设置服名、人数、四角色密码与配置模式。
5. 「控制台」开机，等待 `B2_READY: HostOnline`，再由游戏客户端实际加入、核对角色与世界，创建首份备份。

普通服主不需要 SSH 或手工 Docker 命令。已有世界先迁移副本，验收后再切换现役实例；详见 [维护手册](OPERATIONS.md)。

## 资源与兼容性

| 项目 | 建议或范围 |
|---|---|
| 节点 | Linux x86_64 / amd64；Panel、Wings、Docker 正常运行 |
| 资源起配 | 3 vCPU、6144 MiB RAM、30000 MiB 实例磁盘；按负载调整 |
| 网络 | 可从客户端访问的主分配 UDP 端口；节点能访问 GHCR，维护容器能访问 Steam |
| 容量 | 另留宿主镜像、更新暂存和独立备份空间；面板配额不等于物理剩余空间 |
| 实测 | 历史汉化 Panel v1.15.3.0；本次 Wings v1.13.6、游戏 build 27235125 |

上述资源是建议而非硬性门禁。ARM64、满 16 人多日压力及全部面板版本未验证。Steam 游戏 build 随公开分支变化，镜像标签不是游戏版本锁。

## 正式双镜像

| 用途 | 镜像 |
|---|---|
| Runtime | `ghcr.io/kerneli0/enshrouded-philo-b2:v1.1.1` |
| Installer | `ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.1.1` |

正式 manifest 摘要见下表及发行页。两者须使用同一发行版本；运行镜像以非 root 用户启动游戏，installer 仅在安装/重装阶段由 Wings 调用并在下载前降权。

| 角色 | Manifest SHA-256 |
|---|---|
| Runtime | `sha256:07e2918acb329e5415688f864a6dad49bee8fd8749196f6ff86b8286e987721c` |
| Installer | `sha256:b94cd7cdb292cc5c685b449bf01f109c2b1c1f8dfb0fd12672eba89e052bb493` |

正式镜像来自已实测的 RC2-F2 构建，因此内部标签和冻结源码保留 RC2 身份；公开 GHCR 标签是 v1.1.1，不应通过重命名本地候选 Egg 或自行重新构建来替代发行制品。

## 安全与适用边界

2026-12-10 UTC 同库扫描每张镜像记录 3 Critical、115 High，OpenSSL 六条 High 不再报告。D-Bus/glibc 共 11 条可修复 High 未纳入本次镜像，维护者接受剩余风险。详见 [安全说明](SECURITY.md) 及 [正式风险披露](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/RC2-F2-security-review.md)。扫描报告不是当前实时漏洞保证。使用前请评估风险，保持节点基础设施受支持并定期保存可恢复备份。

游戏就绪不等于公网连接成功，进程正常退出也不等于世界已保存；以实际客户端进入、存档及重载验收为准。

## 文档索引

| 文档 | 内容 |
|---|---|
| [部署指南（中文）](docs/部署指南.md) · [English](docs/DEPLOYMENT.en.md) | 下载校验、导入 Egg、创建服务器、首次联机与验收 |
| [Pterodactyl 2.0 正式版标准部署指南（中英双语）](docs/Pterodactyl-2.0-Standard-Deployment-ZH-EN.md) | 通用 Panel / Wings 原生安装、节点部署及基本验收 |
| [维护手册](OPERATIONS.md) | 电源、配置、更新、备份恢复、计划、迁移与故障排查 |
| [验证说明](VALIDATION.md) | A2/A3/A4 实测范围与限制 |
| [安全说明](SECURITY.md) | 已知风险、报告漏洞 |
| [SBOM](sbom/README.md) | 正式双镜像组件清单及历史归档 |
| [构建与依赖](DEPENDENCIES.md) | 开发者复验，不是普通服主安装教程 |
| [版本变更](CHANGELOG.md) | 版本历史 |
| [第三方组件和许可](THIRD-PARTY.md) | 许可及对应源码；实际发行附件见 Release |
| [v1.0.2 历史部署指南](https://github.com/Kerneli0/Enshrouded-Philo-B2/blob/v1.0.2/docs/部署指南.md) | 旧版存量用户 |

## 反馈与许可

请在 [GitHub Issues](https://github.com/Kerneli0/Enshrouded-Philo-B2/issues) 提供 Panel/Wings 版本、镜像身份、游戏 build、架构、复现步骤和脱敏日志。不要公开密码、Token、密钥、私人节点地址、完整原生配置或世界存档。

本项目原创源码采用 [MIT](LICENSE)。Debian、GE-Proton、Wine、SteamCMD 及其他第三方组件仍适用各自许可。游戏文件由 Steam 下载，本项目不分发游戏资源，不属于游戏开发商或翼龙官方。
