# 构建与依赖说明

本页适用于 Philo-B2 v1.1.0 RC1 开发候选。正式 v1.0.2 的构建说明保存在对应发行标签。

## 构建输入

Linux amd64、Docker Engine、BuildKit/buildx、Bash、Python 3.11 或更新版本。A2 同时导出 OCI 与加载 Docker 镜像，需 BuildKit 和 Buildx 0.13 或更新版本。Dockerfile 固定官方 Dockerfile frontend 摘要和 Debian 13.8-slim 的 amd64 manifest 摘要。

- `image/base/debian.lock.tsv` 记录最终 164 个 Debian 软件包的版本、架构及对应源码版本。其中 89 条新增或升级记录同时固定下载地址、长度和 SHA-256，来自 Debian 官方签名的 trixie、trixie-updates 与 trixie-security 索引。其余包的字节由官方基础镜像摘要固定。
- 取件阶段用固定哈希的 Debian CA 包引导 HTTPS 验证，从官方仓库下载锁定文件。镜像站取件失败时，在锁定日期的 Debian Snapshot 查找相同文件。安装阶段关闭网络，验证包名、架构、版本、长度和摘要，以本地归档安装，并核对完整 dpkg 软件包清单。
- `image/base/proton.lock.tsv` 固定 GE-Proton11-16 和 GE-Proton11-9 的源码提交及 x86_64 归档哈希。构建时从官方发行下载归档，验证哈希，应用保留 Steam 接口的 lsteamclient 兼容调整并验证 Python 语法。保留原始发行和源码许可证。
- SteamCMD 和 Windows 专用服务器 App 2278520 仍由安装流程通过官方渠道取得。安装流程记录实际游戏 build，下载的 SteamCMD bootstrap 在传递给解包步骤时校验当次 SHA-256。

更新依赖时，用当前签名的 Debian 稳定版和安全索引重新解析受支持 amd64 基础镜像的完整清单，再更新锁表、CA 引导和快照来源等对应输入。以两个候选实际构建后的清单及同条件扫描为准。第三方源码与许可说明见 [THIRD-PARTY.md](THIRD-PARTY.md)。

## 本地候选构建

```bash
bash build.sh --dry-run
bash build-check.sh --proton=11-9
bash build-check.sh
```

先验证 11-9 对照镜像，再构建默认 11-16 候选。脚本构建两个目标，并检查平台、入口、用户、信号、共同构建摘要、安装包及兼容层。只有实构建和镜像冒烟均通过才会输出 `PHILO_BUILD_PASS`。开发标签为 `local/philo-b2:v1.1.0-rc1`、`local/philo-b2-installer:v1.1.0-rc1`，对照标签另加 `-proton11-9`。

```bash
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests
```

测试涵盖安装和更新事务、游戏文件校验、容量判断、存档保护和中断恢复。真实 Docker 构建及 Wings/客户端测试结果以 A2/A3 记录为准。

在独立节点运行 `bash tools/a2-validate.sh ../philo-a2-evidence` 采集阶段证据。默认下载本轮专用 Trivy DB。设置 `TRIVY_CACHE_DIR` 可以使用预取 DB，要求其元数据的 `UpdatedAt` 和 `NextUpdate` 覆盖扫描开始时间。脚本将它复制到本轮的 `.trivy-cache/db/`。同轮四份漏洞报告携带独立校验信息，差异脚本拒绝混用其他轮次的报告。

A2 保存实际 OCI index、manifest 和 config 字节与验证结果，核对加载镜像的 ID 和层 DiffID。Buildx 原始 `*.build.json` 仅供诊断。单项 Steam SDK 可对已有镜像执行 `bash tools/a2-sdk-check.sh <runtime-image-id>`，要求容器可连接 Valve 服务。Q4 网络限制由测试节点的出站策略施加，构建器内部探针记录实际结果。
