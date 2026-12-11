# 软件物料清单（SBOM）

## v1.1.1 清单

Release 附件 `RC2-F2-runtime.cdx.json` 与 `RC2-F2-installer.cdx.json` 是 2026-12-10 UTC 原始 Trivy 0.77.0 CycloneDX 输出。各 165 个识别组件（Debian OS + 164 包），保持实际扫描时 RC2 Config identity；与正式 GHCR manifest 的绑定见 `PUBLISHED-IMAGES.json` 及 [发行记录](../docs/v1.1.1-release.md)。各含 23 个 DiffID 属性；SBOM 中属性列表不作为有序 RootFS 层清单。原构建与远程 Config 字节相同，有序 DiffID 在独立构建及正式镜像发布验收中另行核对。SBOM 不保证覆盖兼容层全部嵌套组件或运行时下载内容。

## v1.1.0 正式发行清单

- [Runtime CycloneDX](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-runtime.cdx.json)
- [Installer CycloneDX](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-installer.cdx.json)
- [GE-Proton 11-16 组件来源](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-GE-Proton11-16-components.md)
- [SHA256SUMS](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/SHA256SUMS)

每份 CycloneDX 含 165 个扫描识别组件（Debian 操作系统与 164 个 Debian 软件包）。报告保留 R6 本地构建身份；正式 GHCR manifest 摘要与报告 OCI 引用相符。两张镜像各有 22 个 DiffID，共 23 个不同层摘要。SBOM 中摘要列表不作为有序 RootFS 层列表的替代。原始镜像与有序层身份在发行验收中独立核对。

此清单不保证穷尽 GE-Proton/Wine 所有嵌套组件，也不包括运行时从 Steam 下载的游戏及 SteamCMD 内容。兼容层来源见组件说明；安全风险见 [SECURITY.md](../SECURITY.md)，对应源码见 [THIRD-PARTY.md](../THIRD-PARTY.md)。

## v1.0.2 历史发行清单

原始文件保留在不可变的 v1.0.2 发行 Tag 中；当前 main 不再重复存放。

- [v1.0.2 Runtime](https://github.com/Kerneli0/Enshrouded-Philo-B2/blob/v1.0.2/sbom/runtime.cdx.json)
- [v1.0.2 Installer](https://github.com/Kerneli0/Enshrouded-Philo-B2/blob/v1.0.2/sbom/installer.cdx.json)

基于 Trivy 0.76.2 对 2026-12-01 实机构建镜像导出的 CycloneDX 清单。每份原始清单含 165 个组件（Debian 13.7 与 164 个 Debian 包）。公开版本移除临时扫描路径、维护人员联系字段、非必要镜像元数据，保留包名、版本、许可、软件包标识、源版本及依赖关系；人工附加已从实际镜像确认的 GE-Proton、Wine Gecko、Wine Mono 三个兼容层组件。未覆盖这些兼容层中的所有嵌套子组件或动态下载的 SteamCMD/游戏内容，不把该清单声称为完整覆盖。

准确的 Debian 层历史来源见 [v1.0.2 Debian 源码索引](../docs/archive/v1.0.2-DEBIAN-SOURCES.tsv)，安全记录与适用边界见 [SECURITY.md](../SECURITY.md)，第三方许可及对应源码见 [THIRD-PARTY.md](../THIRD-PARTY.md)。
