# 第三方组件与许可

本项目原创源码及自有文档采用 MIT 许可证（见 LICENSE）。此许可不重新授权任何第三方组件、游戏资源或商标。

| 组件 | 来源及版本信息 |
|---|---|
| OuiHeberg yolks | https://github.com/OuiHeberg/yolks。v1.0.2 标签的 Dockerfile 记录固定 amd64 镜像摘要。对应上游提交 e98d04742d6a5e69fa0f026392cd0d9c6858bc03。 |
| GE-Proton | https://github.com/GloriousEggroll/proton-ge-custom。v1.0.2 基线为 GE-Proton11-9；v1.1.0 正式为 GE-Proton11-16，源码提交见 `image/base/proton.lock.tsv`。Proton、Wine 及所含组件使用各自许可。 |
| Debian 系统库 | https://www.debian.org/。v1.1.0 正式构建以 `image/base/debian.lock.tsv` 记录实际软件包及来源。 |
| SteamCMD | https://developer.valvesoftware.com/wiki/SteamCMD；由官方 HTTPS 地址在使用者安装时取得 |
| 雾锁王国专用服务器 | Steam App 2278520，Windows depot 2278521；用户安装时下载，不包含实际游戏二进制和游戏素材 |
| Pterodactyl Panel / Wings | https://pterodactyl.io/；由管理员独立部署 |

本项目随附固定版本的 OuiHeberg yolks MIT 许可证（[原文](https://github.com/OuiHeberg/yolks/blob/e98d04742d6a5e69fa0f026392cd0d9c6858bc03/LICENSE.md)）及 GE-Proton11-9 的 LICENSE、LICENSE.proton、dist.LICENSE，见 [image/licenses](image/licenses)。这些原始许可和版权通知随两个镜像保留在 /opt/b2/licenses/，不替代各子组件自己的许可证。GE-Proton 官方项目提供各子组件许可。构建镜像要保留上游版权/许可文件；需要随二进制提供对应源代码、许可证正文或其他通知的组件，须按照实际版本及适用许可履行义务。基础镜像重新分发不能只凭顶层仓库许可判断。

本源码包不附带上游 OCI 层、SteamCMD、游戏内容或实际用户数据。镜像构建所下载的 Debian 包依据锁定摘要检查内容；不包含下载缓存。第三方组件的分发权利和来源与许可证必须根据实际最终镜像确认，MIT 不覆盖第三方镜像的全部层。

本项目并非游戏或面板官方项目，不主张上游项目对本项目提供背书。

## v1.1.1 对应源码

RC2-F2 继续使用同一 GE-Proton 11-16 及兼容调整。最终 164 个 Debian 包与 R6 的源版本仅有三项 OpenSSL 更新；使用 [v1.1.0 Release](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.0) 对应源码附件，按该版 SHA256SUMS 核对，并提供本次新增 OpenSSL 3.5.10-1~deb13u1 的完整 .dsc、原始归档、Debian 打包归档和签名文件。本版 Release 附件 `RC2-F2-DEBIAN-SOURCE-INDEX.tsv` 合并最终 164 项与 3 项已知历史替换版本，不宣称穷尽不可变基础层。本次新增实际对应源码见 [RC2-F2-openssl-corresponding-source.tar.gz](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.1/RC2-F2-openssl-corresponding-source.tar.gz)，SHA-256 `8257b6e45adf53f5f26d73a9e9d72c3ed50664ce0c45487cebe377007cec59f8`（53,364,827 字节）。旧版 OpenSSL 3.5.9-1~deb13u1 如需补取，可从 [Debian Snapshot 精确版本](https://snapshot.debian.org/package/openssl/3.5.9-1~deb13u1/) 获取；不要从滚动安全池取替代版本。历史未变化源码继续使用 v1.1.0 Release 实际附件并保持获取渠道；索引不等同实际对应源码。各组件原许可证继续适用。

## v1.1.0 正式发行对应源码

正式 R6 构建直接使用官方 Debian。GE-Proton 版本和源码提交见 `image/base/proton.lock.tsv`，两个版本的发行归档均自带发行许可。源码许可和版权告知见 `image/licenses`。`image/base/prepare-proton.py` 保留来自旧版上游配方的 lsteamclient 兼容调整及版权告知。正式发行对应源码以 [v1.1.0 Release](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.1.0) 的实际附件为准，包括 Debian、GE-Proton 11-16 及相关组件归档。先下载 [SHA256SUMS](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/SHA256SUMS) 并校验，再按 [Debian 源码索引](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-DEBIAN-SOURCE-INDEX.tsv) 和 [GE-Proton 组件来源](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.1.0/R6-GE-Proton11-16-components.md) 定位精确版本；不要以 v1.0.2 的源码归档替代 v1.1.0。历史许可证副本不代替新归档内的许可通知。

## v1.0.2 发行镜像的对应源码

### Debian

[v1.0.2 Debian 源码索引](docs/archive/v1.0.2-DEBIAN-SOURCES.tsv) 来自两张镜像实际共有的 Debian 包安装记录及历史层，包含 179 条二进制包/版本记录、112 组对应源码包/版本；涵盖最后文件系统中 164 个包及被更新覆盖的旧层版本。按 `source_package`、`source_version` 查找，而非仅按二进制包的版本或当前 Debian stable 版本查找。

每行提供精确版本的 [Debian Snapshot](https://snapshot.debian.org/) 源码归档入口及 Debian Sources 浏览入口。对应源码包括该版本的 .dsc、原始源码（如适用）、Debian 打包源码/补丁及构建文件；下载归档时应按 .dsc 检查对应文件及校验值。浏览入口不等于完整可下载源码档案。

### Proton、Wine Gecko、Wine Mono 及基础镜像

- 基础镜像： [OuiHeberg yolks 源码，固定提交](https://github.com/OuiHeberg/yolks/tree/e98d04742d6a5e69fa0f026392cd0d9c6858bc03)。
- GE-Proton11-9：[精确源码提交](https://github.com/GloriousEggroll/proton-ge-custom/tree/01bfbf67b35418fdd705f2be09e0bfb43eece24b)；[对应发行版](https://github.com/GloriousEggroll/proton-ge-custom/releases/tag/GE-Proton11-9)。获取完整源码时执行递归子模块检出，而不是仅下载不包含子模块的 GitHub 自动生成源码压缩包。
- 该基础镜像使用的 GE-Proton x86_64 发行 tar.gz SHA512：`30160946a5e4ffdf1f29d6f83a3d27108f6aa71b6aa59095b2c2260fe3a003b62acf8fdcb02a3dfc602b28473f5679d8a3eaee5a8adb141c1dfa01c42888da2d`。上游基础镜像对 `proton` 中一处禁用 lsteamclient 的调用替换为 `pass`，其余兼容层依赖仍来自该版本；修改方法见上游固定提交构建文件。对应源码是上述源码及该修改，不是任意最新版本。
- Wine Gecko 2.47.4：[WineHQ 版本归档（含源码）](https://dl.winehq.org/wine/wine-gecko/2.47.4/)；[项目源码](https://sourceforge.net/p/wine/wine-gecko/)。
- Wine Mono 11.3.0：[固定版本源码](https://github.com/wine-mono/wine-mono/tree/wine-mono-11.3.0)；[官方版本发行](https://github.com/wine-mono/wine-mono/releases/tag/wine-mono-11.3.0)；[WineHQ 归档](https://dl.winehq.org/wine/wine-mono/11.3.0/)。

获取 GE-Proton 的源树示例（开发者使用，不是普通服主部署步骤）：

```bash
git clone https://github.com/GloriousEggroll/proton-ge-custom.git ge-proton
cd ge-proton
git checkout 01bfbf67b35418fdd705f2be09e0bfb43eece24b
git submodule update --init --recursive
```

### 发行版完整源码归档

对应源码归档已按实际镜像版本收集，包含 112 组 Debian 源码及其 .dsc、原始和打包材料；上游固定提交的完整递归子模块，以及实际使用的 GE-Proton 修改。所有归档随 [v1.0.2 发行附件](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/tag/v1.0.2) 提供。

| 归档 | 字节数 |
|---|---:|
| [debian-corresponding-source.tar.gz.part001](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/debian-corresponding-source.tar.gz.part001) | 531,474,850 |
| [ouiheberg-yolks.tar.gz.part001](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/ouiheberg-yolks.tar.gz.part001) | 48,800 |
| [ge-proton-11-9.tar.gz.part001](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/ge-proton-11-9.tar.gz.part001) | 747,490,786 |
| [wine-mono-11.3.0.tar.gz.part001](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/wine-mono-11.3.0.tar.gz.part001) | 436,814,191 |
| [xalia-0.5.0.tar.gz.part001](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/xalia-0.5.0.tar.gz.part001) | 360,886 |
| [wine-gecko-2.47.4-src.tar.xz](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/wine-gecko-2.47.4-src.tar.xz) | 197,407,844 |
| [xrandr-1.5.4.tar.xz](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/xrandr-1.5.4.tar.xz) | 182,784 |
| [icu4c-68_2-src.tgz](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/icu4c-68_2-src.tgz) | 24,737,478 |

下载需要的归档和 [SHA256SUMS](https://github.com/Kerneli0/Enshrouded-Philo-B2/releases/download/v1.0.2/SHA256SUMS)，在同一目录执行校验。下载全部附件时可直接运行 `sha256sum -c SHA256SUMS`；只校验单项时可运行 `grep -F '  文件名' SHA256SUMS | sha256sum -c -`（将文件名替换为实际文件名）。

本版本的 `.tar.gz.part001` 均为单片压缩包，可直接解压，如：
```bash
mkdir -p debian-source
tar -xzf debian-corresponding-source.tar.gz.part001 -C debian-source
```
若后续版本有多个连续编号分片，须先下载全部分片、逐片验证，再按编号拼接为完整 tar.gz。Wine Gecko 与 XRandR 的 `.tar.xz` 用 `tar -xJf` 解压，ICU 的 `.tgz` 用 `tar -xzf` 解压。GE-Proton 归档还包含基础镜像应用的 lsteamclient 补丁。对应源码中的原始许可证、版权声明及构建材料继续适用。

项目在分发二进制期间维护上述精确版本的源码获取渠道。各第三方组件按其适用许可分发，包括需要时的修改、构建和再链接条件；MIT 不重新授权第三方组件。如无法从附件取得对应源码，请通过仓库反馈，勿提交私有数据。

[SBOM](sbom/README.md) 对第三方兼容层仅列已确认的版本，不把自动扫描无法识别的所有组件视为已检查完毕。
