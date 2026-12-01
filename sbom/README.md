# 软件物料清单（SBOM）

- [Runtime](runtime.cdx.json)
- [Installer](installer.cdx.json)

基于 Trivy 0.76.2 对 2026-12-01 实机构建镜像导出的 CycloneDX 清单。每份原始清单含 165 个组件（Debian 13.7 与 164 个 Debian 包）。公开版本移除临时扫描路径、维护人员联系字段、非必要镜像元数据，保留包名、版本、许可、软件包标识、源版本及依赖关系；人工附加已从实际镜像确认的 GE-Proton、Wine Gecko、Wine Mono 三个兼容层组件。未覆盖这些兼容层中的所有嵌套子组件或动态下载的 SteamCMD/游戏内容，不把该清单声称为完整覆盖。

准确的 Debian 层历史来源见 [DEBIAN-SOURCES.tsv](../docs/DEBIAN-SOURCES.tsv)，安全记录与适用边界见 [SECURITY.md](../SECURITY.md)，第三方许可及对应源码见 [THIRD-PARTY.md](../THIRD-PARTY.md)。
