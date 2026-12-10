# 软件物料清单（SBOM）

## v1.1.0 RC1 候选

从本轮 A2 证据目录取得 `candidate-runtime.cdx.json` 和 `candidate-installer.cdx.json`。每份报告由 Trivy 从实际加载的镜像 ID 生成，脚本核对报告中的镜像 ID、层 DiffID 和构建记录。对应关系见同目录的 `*.image-id`、`*.diffids.json`、`sbom-identities.log` 和 `SHA256SUMS`。裁剪组实测时另生成 `no-winbind-*.cdx.json`。

候选构建前可核对 Debian 与 Proton 的精确锁表。最终发行时，以实际发布的双镜像和相应 SBOM 为准，并保留 Proton 组件清单来补充自动扫描覆盖。

## v1.0.2 历史发行清单

- [v1.0.2 Runtime](v1.0.2/runtime.cdx.json)
- [v1.0.2 Installer](v1.0.2/installer.cdx.json)

基于 Trivy 0.76.2 对 2026-12-01 实机构建镜像导出的 CycloneDX 清单。每份原始清单含 165 个组件（Debian 13.7 与 164 个 Debian 包）。公开版本移除临时扫描路径、维护人员联系字段、非必要镜像元数据，保留包名、版本、许可、软件包标识、源版本及依赖关系；人工附加已从实际镜像确认的 GE-Proton、Wine Gecko、Wine Mono 三个兼容层组件。未覆盖这些兼容层中的所有嵌套子组件或动态下载的 SteamCMD/游戏内容，不把该清单声称为完整覆盖。

准确的 Debian 层历史来源见 [DEBIAN-SOURCES.tsv](../docs/DEBIAN-SOURCES.tsv)，安全记录与适用边界见 [SECURITY.md](../SECURITY.md)，第三方许可及对应源码见 [THIRD-PARTY.md](../THIRD-PARTY.md)。
