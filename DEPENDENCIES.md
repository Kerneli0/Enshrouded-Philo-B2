# 构建与依赖说明

v1.1.1 正式双镜像沿用冻结 RC2-F2，不重建。此页是开发者复验指南，不是普通服主安装教程。普通部署请使用 [Release](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.1) 的正式 Egg 与 GHCR 镜像。历史版本见各自标签。

## 构建输入

Linux amd64、Docker Engine、BuildKit/buildx、Bash、Python 3.11 或更新版本。在构建客户端获取 Proton 归档需 curl。A2 使用 BuildKit 和 Buildx 0.13 或更新版本及独立的 `docker-container` 构建器。普通 `docker` 驱动搭配经典镜像存储无法使用 OCI exporter。A2 在启动阶段记录构建器缓存，再用小镜像实测 OCI 导出与 Docker 加载。Dockerfile 固定官方 Dockerfile frontend 摘要及 Debian 13.8-slim 的 amd64 manifest 摘要。

- `image/base/debian.lock.tsv` 记录最终 164 个 Debian 软件包的版本、架构及对应源码版本。其中 91 条新增或升级记录固定下载地址、长度和 SHA-256，来自 Debian 官方签名的 trixie、trixie-updates 与 trixie-security 索引。其余包由官方基础镜像摘要固定。
- 取件阶段用固定哈希的 Debian CA 包引导 HTTPS 验证，从官方仓库下载锁定文件。镜像站取件失败时，在锁定日期的 Debian Snapshot 查找相同文件。安装阶段关闭网络，验证包名、架构、版本、长度和摘要，以本地归档安装，并核对完整 dpkg 软件包清单。
- `image/base/proton.lock.tsv` 固定 GE-Proton11-16 和 GE-Proton11-9 的源码提交及 x86_64 归档 SHA-512。`build.sh` 在客户端取得官方归档，也可用 `PHILO_PROTON_DIR` 指定专用目录。Buildx 通过本地 `proton_material` 上下文传入归档，Dockerfile 在 `--network=none` 阶段重验 SHA-512，再应用保留 Steam 接口的 lsteamclient 兼容调整并验证 Python 语法。保留原始发行和源码许可证。
- `image/base/debian-no-winbind.lock.tsv` 用于裁剪试验。从原始顶层请求移除 `winbind` 后重新求解，得到 69 条新增或升级及 142 项完整 Debian 清单。`--no-winbind` 选择该锁表，两张试验镜像标签均带 `-no-winbind`。正式采用前应在隔离实例复测 Proton、认证、联机、停服保存与重连。
- SteamCMD 和 Windows 专用服务器 App 2278520 由安装流程通过官方渠道取得。安装流程记录实际游戏 build，下载的 SteamCMD bootstrap 在传递给解包步骤时校验当次下载的 SHA-256；该摘要由同次下载计算，不是独立的上游固定摘要证明。

更新依赖时，用当前签名的 Debian 稳定版和安全索引重新解析受支持 amd64 基础镜像的完整清单，再更新锁表、CA 引导和快照来源等对应输入。以两个镜像角色的实际安装清单及同条件扫描为准。[第三方源码与许可](THIRD-PARTY.md)

本轮新增 OpenSSL 3.5.10-1~deb13u1 三包锁定。对应最终包清单的[历史锁表源码定位索引](docs/archive/DEBIAN-SOURCES-v1.1.1-rc1.tsv)是从锁表生成的，非实际镜像完整历史层证据；本次发行补充实际 SBOM 与对应源码记录，完整性边界见 [发行记录](docs/v1.1.1-release.md)。RC1/R2 施工记录已归档至 [历史文档](docs/archive/README.md)，不作为当前操作指令。v1.1.1 复验应检出发行记录中的冻结构建提交；本分支仅保留开发工具。

## 本地候选构建（开发者）

正式 Egg 只保留在仓库根目录；历史测试基线位于 `tests/fixtures/eggs/`，候选生成输出位于 `tools/candidates/`。内部 RC2 版本用于复现，不能代替公开 GHCR v1.1.1。

```bash
bash build.sh --dry-run
bash build-check.sh --proton=11-9
bash build-check.sh
bash build-check.sh --no-winbind
```

建立 Proton 对照时先验证 11-9，再构建 11-16 默认候选和裁剪试验镜像。R6 定向复验直接构建 11-16 默认双镜像。脚本检查两个目标的平台、入口、用户、信号、共同构建摘要、安装包及兼容层。实构建和冒烟均通过时输出 `PHILO_BUILD_PASS`。默认开发标签为 `local/philo-b2:v1.1.1-rc2`、`local/philo-b2-installer:v1.1.1-rc2`，对照标签另加 `-proton11-9`。脚本按示例用 `bash` 或 `sh` 调用。

```bash
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests
```

测试涵盖安装与更新事务、游戏文件校验、存档保护、中断恢复及 A2 检查。

## 历史 A2 深度复验（按需，不是普通维护发布的必经流程）

以下保留原独立构建与出网验证方法，供专项复验使用。独立 A2 审核包曾提供 `run-a2.sh` 取证入口，该包装器不在冻结公开源码树中。从源码检出目录也可执行下列命令。请替换策略日志路径。

```bash
sh image/base/proton-archive.sh fetch image/base/proton.lock.tsv 11-16 ../proton-inputs
PHILO_PROTON_DIR=../proton-inputs A2_Q4_POLICY_LOG=/path/to/transparent-proxy.log \
    bash tools/a2-validate.sh ../philo-a2-evidence --candidate-only
```

为测试构建器的实际出网配置 Q4 策略。先备齐 Proton 归档，再屏蔽 `ghcr.io`、`github.com`、`codeload.github.com`。允许 Docker Hub、Debian 与 Debian Snapshot。Steam SDK 需要 Valve 出网。若整个 VM 屏蔽 GHCR，提前载入锁定的 v1.0.2 对照双镜像。Q4 在同一 BuildKit worker 探测原镜像和原 Git、归档地址，核对节点策略日志中本轮新增的 `UTC时间 DENY dst=目标IP:443 host=域名` 记录。日志须匹配探针的 TLS ClientHello、目的地址和时间窗。实际验收由独立节点操作者提供并留存策略来源和原始日志。沿用基础镜像的证书信任库。

A2 使用 Trivy 0.77.0，默认下载本轮专用 DB。设置 `TRIVY_CACHE_DIR` 可以使用预取 DB，元数据须满足 `UpdatedAt ≤ 扫描开始时刻 < NextUpdate`。脚本将 DB 复制到本轮 `.trivy-cache/db/`。定向复验生成正式基线和默认候选的四份同库漏洞报告、候选双 SBOM、两份按 image ID 采集的 Proton 清单及漏洞差异。用 `--with-no-winbind` 可同时采集裁剪双镜像。只给证据目录参数会运行原完整流程，含 11-9 对照，此时须另备 11-9 归档。差异表中 `package_not_in_inventory` 表示包已从候选清单移除，对应原严重度见 `baseline_severity`。

A2 保存 OCI index、manifest 与 config 的原始字节，并校验 Docker、漏洞报告、CycloneDX 与实际镜像的对应关系。SBOM 的镜像 ID 和 DiffID 必须与构建记录相同。`source-commit.txt` 与 `source-tree.txt` 绑定 Git 源码，镜像 OCI revision 对应构建入口对 `image/` 内容计算的摘要。运行 `bash tools/a2-sdk-check.sh <runtime-image-id>` 可单次验证 Steam SDK。正式取证遇到 `APP_INFO_ROOT` 会在同一镜像 ID 上启动干净容器复测，最多追加两次，每次保留日志与退出码。
