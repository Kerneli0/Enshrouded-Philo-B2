# 构建与依赖说明

普通服主不需要执行本页命令。该文档用于开发、维护或自行构建镜像的管理员。

## 构建环境

Linux amd64，Docker Engine、BuildKit/buildx、Bash、Python 3。运行环境沿用标准翼龙 Panel/Wings；不要求固定宿主 UID/GID 或宿主许可文件。

固定基础镜像：`ghcr.io/ouiheberg/yolks@sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf`，兼容运行层 GE-Proton11-9。基础镜像及精确 Debian 补丁用于保留实际验证过的兼容性。仅在有意升级依赖时修改它们并执行相关回归测试。

## 现有 Debian 更新

| 包 | 版本 | 架构 |
|---|---|---|
| libc-bin | 2.41-12+deb13u5 | amd64 |
| libc-l10n | 2.41-12+deb13u5 | all |
| libc6 | 2.41-12+deb13u5 | amd64 |
| libc6-i386 | 2.41-12+deb13u5 | amd64 |
| libfreetype6 | 2.13.3+dfsg-1+deb13u2 | amd64 |
| libgssapi-krb5-2 | 1.21.3-5+deb13u2 | amd64 |
| libk5crypto3 | 1.21.3-5+deb13u2 | amd64 |
| libkrb5-3 | 1.21.3-5+deb13u2 | amd64 |
| libkrb5support0 | 1.21.3-5+deb13u2 | amd64 |
| libnghttp2-14 | 1.64.0-1.1+deb13u2 | amd64 |
| libzstd1 | 1.5.7+dfsg-1+deb13u1 | amd64 |
| locales | 2.41-12+deb13u5 | all |
| login.defs | 1:4.17.4-2+deb13u1 | all |
| passwd | 1:4.17.4-2+deb13u1 | amd64 |

`image/security/lock.json` 保存每个 Debian 包的详细包名、版本、来源文件名、大小和 SHA256。构建使用官方 Debian HTTPS 地址与锁定文件；在独立阶段下载并验证实际字节，再离线应用补丁，不将临时 .deb 文件复制到最终镜像。

## 本地构建

```bash
./build.sh --dry-run
./build-check.sh
```

前者只预览命令；后者构建 runtime 和 installer 并检查平台、启动入口、共同源摘要、指定软件包及兼容层。构建成功时输出 PHILO_BUILD_PASS。构建使用当前 Docker context；不推送镜像，不启动游戏，不修改 Panel。生成的正式标签：

- `ghcr.io/kerneli0/enshrouded-philo-b2:v1.0.2`
- `ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.0.2`

本地加入 Registry 形式的标签并不意味已上传。自行构建用于本地开发时，在 Egg 中按节点约定采用本地镜像设置；公开发布版本必须使用真实且可匿名拉取的镜像。

若锁定 Debian 文件已从普通镜像站移走，可以把合法来源的精确匹配 .deb 放入 `image/security/debs/`，构建程序仍核对大小和 SHA256。不可以无提示选择其他版本。若无法取到精确来源，构建会明确失败，不伪装成功。

## 自测

```bash
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests -v
```

测试覆盖 Egg 合约、两个镜像构建入口、配置、SteamCMD、安装更新、资产保护、游戏就绪、信号停止及恢复场景。单元测试不能取代实际 Docker 构建或真实游戏测试。

为了使实际发布镜像仅包含已检查的 manifest、config 和层，默认不自动附加 BuildKit attestations；最终发布另行提供审查后的独立 SBOM。构建源摘要用于追溯镜像对应源码，不是服主部署门禁；下载缓存不参与摘要。首次获取 SteamCMD 与实际游戏文件发生在安装后，不把游戏资源作为发行镜像素材。

依赖和许可参见 [第三方组件与许可](THIRD-PARTY.md)。正式发布者需完成实际最终镜像的安全扫描、SBOM 和第三方再分发义务核对。
