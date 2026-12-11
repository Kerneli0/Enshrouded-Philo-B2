# 安全报告与依赖维护

本页记录 v1.1.1 发行风险及 v1.1.0/v1.0.2 历史风险；不是实时漏洞保证。

## 报告漏洞

请通过 GitHub 仓库的私密漏洞报告入口（如已开启）向维护者报告；若只能创建公开 Issue，仅提供足够复现的脱敏说明，不要公开有效凭据、私人节点信息、未经修复的利用细节或真实玩家数据。

## v1.1.1 正式镜像风险披露

2026-12-10 UTC 同库 Trivy 0.77.0；每镜像 3 Critical、115 High、332 Medium、227 Low、62 Unknown。OpenSSL 3.5.10-1~deb13u1 消除六条 High（CVE-2026-107494、CVE-2026-124709 的三包记录）；全级别净减少 39、无新增或升高。LMDB 三条 Critical 与 104 条无修复 High 保留；D-Bus CVE-2026-143951、glibc CVE-2026-136270 共 11 条可修复 High、全级别 76 条可修复记录未整改，维护者明确接受剩余风险。无忽略规则，不代表零漏洞。未进行凭据和配置扫描。

详见 [发行记录](docs/v1.1.1-release.md) 与 Release 附件 `RC2-F2-security-review.md`。

## v1.1.0 正式镜像风险披露

2026-12-05 同库复核使用 Trivy 0.77.0。正式发行保留 A3 实测 R6 双镜像，未纳入后续 OpenSSL 修复。每张镜像当时记录 Critical 3、High 101，其中 6 条 High 有修复版本（2 个 CVE × 3 个包）。

| 事项 | 发行时记录 |
|---|---|
| OpenSSL | CVE-2026-107494、CVE-2026-124709；openssl、libssl3t64、openssl-provider-legacy |
| 已安装版本 | `3.5.9-1~deb13u1` |
| 当时记录的修复版本 | `3.5.10-1~deb13u1`（Debian DSA-6682-1） |
| LMDB Critical | CVE-2019-16224、CVE-2019-16225、CVE-2019-16227；当时无稳定修复版本字段，Debian 标为 no-dsa |

完整风险、版本与例外说明见 [R6-security-review.md](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-security-review.md)。发行时接受已披露风险不代表漏洞不可利用，也不代表风险状态永远不变。管理员应根据实际部署评估是否采用。后续安全更新应重新锁定依赖、构建双镜像、扫描并定向实机复验，以新版本发布，不覆盖已有冻结镜像。

对实际 runtime、installer 和上一版本基线应使用同一 Trivy、同一份新鲜 DB 与同一选项比较；通过 Debian 安全跟踪及签名仓库核对软件包和修复版本。参见 [构建与依赖](DEPENDENCIES.md)、[Debian 安全追踪](https://security-tracker.debian.org/tracker/)、[SBOM](sbom/README.md)。

## v1.0.2 镜像依赖扫描

2026-12-01，Trivy 0.76.2，Debian 13.7，Linux amd64。两张正式候选镜像的 Debian 软件包漏洞记录一致：Critical 3、High 86、Medium 308、Low 237、Unknown 30，共 664 条。31 个去重 Critical/High CVE 在该次报告中没有可用的修复版本字段。这不代表永远没有补丁，也不代表均可被游戏客户端利用。数据库版本、判定与风险会变化。

已应用 14 个精确 Debian 软件包安全更新；详见 [构建与依赖](DEPENDENCIES.md)。[软件物料清单](sbom/README.md) 记录扫描可识别的 164 个 Debian 包和操作系统，以及人工补充的兼容层版本。它不是完整的软件组成分析或第三方游戏二进制漏洞审计。

| 级别 | CVE | 报告软件包 | 记录数 |
|---|---|---|---:|
| CRITICAL | [CVE-2019-16224](https://security-tracker.debian.org/tracker/CVE-2019-16224) | liblmdb0 | 1 |
| CRITICAL | [CVE-2019-16225](https://security-tracker.debian.org/tracker/CVE-2019-16225) | liblmdb0 | 1 |
| CRITICAL | [CVE-2019-16227](https://security-tracker.debian.org/tracker/CVE-2019-16227) | liblmdb0 | 1 |
| HIGH | [CVE-2019-16226](https://security-tracker.debian.org/tracker/CVE-2019-16226) | liblmdb0 | 1 |
| HIGH | [CVE-2019-16228](https://security-tracker.debian.org/tracker/CVE-2019-16228) | liblmdb0 | 1 |
| HIGH | [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | libncurses6, libncursesw6, libtinfo6, ncurses-base, ncurses-bin | 5 |
| HIGH | [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | libssl3t64, openssl, openssl-provider-legacy | 3 |
| HIGH | [CVE-2026-113351](https://security-tracker.debian.org/tracker/CVE-2026-113351) | libexpat1 | 1 |
| HIGH | [CVE-2026-115506](https://security-tracker.debian.org/tracker/CVE-2026-115506) | libexpat1 | 1 |
| HIGH | [CVE-2026-117610](https://security-tracker.debian.org/tracker/CVE-2026-117610) | libexpat1 | 1 |
| HIGH | [CVE-2026-118370](https://security-tracker.debian.org/tracker/CVE-2026-118370) | libexpat1 | 1 |
| HIGH | [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | libsqlite3-0 | 1 |
| HIGH | [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | libsqlite3-0 | 1 |
| HIGH | [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | libsqlite3-0 | 1 |
| HIGH | [CVE-2026-12064](https://security-tracker.debian.org/tracker/CVE-2026-12064) | curl, libcurl4t64 | 2 |
| HIGH | [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | libssl3t64, openssl, openssl-provider-legacy | 3 |
| HIGH | [CVE-2026-15308](https://security-tracker.debian.org/tracker/CVE-2026-15308) | libpython3.13-minimal, libpython3.13-stdlib, python3.13, python3.13-minimal | 4 |
| HIGH | [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | libsystemd0, libudev1 | 2 |
| HIGH | [CVE-2026-19445](https://security-tracker.debian.org/tracker/CVE-2026-19445) | libpython3.13-minimal, libpython3.13-stdlib, python3.13, python3.13-minimal | 4 |
| HIGH | [CVE-2026-19553](https://security-tracker.debian.org/tracker/CVE-2026-19553) | libpython3.13-minimal, libpython3.13-stdlib, python3.13, python3.13-minimal | 4 |
| HIGH | [CVE-2026-34980](https://security-tracker.debian.org/tracker/CVE-2026-34980) | libcups2t64 | 1 |
| HIGH | [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | libacl1 | 1 |
| HIGH | [CVE-2026-55453](https://security-tracker.debian.org/tracker/CVE-2026-55453) | libcups2t64 | 1 |
| HIGH | [CVE-2026-7210](https://security-tracker.debian.org/tracker/CVE-2026-7210) | libpython3.13-minimal, libpython3.13-stdlib, python3.13, python3.13-minimal | 4 |
| HIGH | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 9 |
| HIGH | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 9 |
| HIGH | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 9 |
| HIGH | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 9 |
| HIGH | [CVE-2026-82049](https://security-tracker.debian.org/tracker/CVE-2026-82049) | libpython3.13-minimal, libpython3.13-stdlib, python3.13, python3.13-minimal | 4 |
| HIGH | [CVE-2026-8458](https://security-tracker.debian.org/tracker/CVE-2026-8458) | curl, libcurl4t64 | 2 |
| HIGH | [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | perl-base | 1 |

## 风险处置与推荐部署

- LMDB 的三个 Critical 和两个 High 需涉及处理攻击者可控的 LMDB 数据库等条件；Debian 对此类问题的紧迫度与通用 CVSS 分级不同。liblmdb0 通过 libldb2、Samba/Winbind 依赖链被保留，项目自有运行逻辑不直接调用 LMDB。未验证所有 Proton、Wine、Steam 及游戏内部代码的可达性，故不宣称这些风险不可利用。
- CUPS、systemd-homed 等服务类问题在默认部署没有相应服务端软件包；其他特权工具、XML/SQL/协议解析等问题取决于实际调用路径。不要把游戏容器作为通用服务、运维终端或不可信输入处理平台。
- 自有归档恢复路径只接纳目录或普通文件，拒绝符号链接及硬链接，按路径校验写入；不据此宣布 Python 标准库或第三方解包代码已修复。
- 正常翼龙部署使用非 root 游戏进程、标准 Docker 隔离，不挂载宿主 Docker socket、宿主敏感目录或额外特权；installer 只用于面板原生安装任务。保持 Panel、Wings、宿主内核和 Docker 处于受支持版本。
- 仅开放部署所需的游戏端口及独立管理端口；仅授权可信用户上传、恢复和管理文件。使用可信备份；密码及账号不要写进镜像。
- 随上游修复发布及时重建镜像，并对实际影响功能做针对性回归。没有可用升级的风险在发布说明中保留，不通过隐藏条目或删除兼容性依赖伪造零漏洞结果。

上述措施是正常安全维护建议，不构成额外的节点绑定、授权文件、固定 UID 或实例门禁。公开发行软件使用者仍应按自身威胁模型评估第三方依赖风险。
