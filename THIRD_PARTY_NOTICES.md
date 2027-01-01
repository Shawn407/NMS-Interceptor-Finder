# 第三方组件与分发范围 / Third-party notices

简体中文 · [English](#english)

## 项目授权范围

Copyright (c) 2026 Shawn407 and contributors

主程序免费公开源码（Source-Available）。本版本的原创代码、文档及整体发行版中项目方有权许可的部分采用非商业许可 [PolyForm Noncommercial 1.0.0](LICENSE)（SPDX 标识 `PolyForm-Noncommercial-1.0.0`）。严禁任何商业用途与收费倒卖，包括出售软件或网盘链接、收费使用、套壳微信小程序插入广告或收取会员费，以及有偿代寻船、代定位。

分发主程序的全部或部分内容时，请一并提供许可全文或[官方许可网址](https://polyformproject.org/licenses/noncommercial/1.0.0)，并原样附上许可方提供的所有以 `Required Notice:` 开头的纯文本声明。

NMS Shipwright 的上游代码保留原 MIT 许可。本项目的非商业条款不替代原有的第三方许可，不改变此前已授予的 MIT 权利，也不授予游戏内容、商标或第三方二进制的权利。

## 随源码提供

本项目独立建仓，未继承 NMS Shipwright 的仓库历史。工坊、调度、界面、项目和本地数据管理由本项目实现。部分文件确实改编自 [NMS Shipwright 1.9.1](https://github.com/S-T-0-7/NMS-Shipwright/tree/5b02525ce43e90ac3d16288b0f93e419cf4f4353) 的 nms_procgen 模块，参考提交为 5b02525ce43e90ac3d16288b0f93e419cf4f4353。该来源按 MIT 授权。

Copyright (c) 2026 Shikhar Tiwari

[完整版权、许可原文与原作者声明](third_party/NMS-Shipwright/LICENSE) 随本项目源码和桌面构建一起保留。

| 本项目位置 | 来源、修改与用途 |
| --- | --- |
| src/adapters/descriptor.py | mbin.py 的描述树解析，改为显式字节输入，增加边界检查 |
| src/engine/shapes/ | anim、gamefiles、gamemeta、generator、mbin、model3d、skin、textures 的内存适配，用于两类飞船的本地读取和预览，不在磁盘缓存游戏素材 |
| tests/fixtures/euclid.json | 用该工具生成的 8 组结构化回归样本，含地址、种子、部件标识及数值。仅作测试，程序不从中取搜索结果 |

前端使用原生 HTML、CSS、JavaScript、WebGL 与系统字体。没有捆绑前端框架、网络字体、第三方图标包或远程脚本。离线示意符文由本项目绘制，名称和编号参考[传送门符文表](https://nomansskygame.wiki/tools/portal-glyphs/)。真实图形只在运行中从本机读取。

顶部项目链接使用 GitHub 官方[标识包](https://brand.github.com/GitHub_Logos.zip)中的白色 Invertocat（原始 SVG）。该标识归 GitHub 所有，仅用于链接本项目的 GitHub 页面，遵循 [GitHub 品牌使用说明](https://brand.github.com/foundations/logo)，不在主程序的 PolyForm 许可范围内。

## 工坊与本地资源读取

[开发者依赖清单](requirements.txt) 固定 Windows x64 对应的 CPython 3.12 与 3.14 软件包及其 SHA-256。桌面版用 CPython 3.14.4。以下运行库在[构建时](scripts/package.py)从已校验的上游软件包中选取，随主程序放在 runtime/Lib/site-packages，搭船和浏览蓝图不要求安装独立计算引擎。NumPy 自动生成配置中的构建机临时路径已移除，只影响构建信息展示。

| 依赖 | 权利人或项目 | 许可及用途 |
| --- | --- | --- |
| [pefile 2024.8.26](https://pypi.org/project/pefile/2024.8.26/) | Ero Carrera | MIT，读取 PE 格式 |
| [hgpaktool 1.1.3](https://pypi.org/project/hgpaktool/1.1.3/) | monkeyman192 | MIT，读取资源封包 |
| [lz4 4.4.5](https://pypi.org/project/lz4/4.4.5/) | Steeve Morin 等 | BSD-3-Clause。原生 LZ4 1.9.4 与 xxHash 采用 BSD-2-Clause，解压 |
| [zstandard 0.26.0](https://pypi.org/project/zstandard/0.26.0/) | Gregory Szorc 等 | BSD-3-Clause。原生 Zstandard 1.6.0 采用 BSD 许可选项，解压 |
| [NumPy 2.6.0](https://pypi.org/project/numpy/2.6.0/) | NumPy Developers 及内含库权利人 | BSD-3-Clause、0BSD、MIT、CC0-1.0 等，矩阵、颜色和网格运算。Windows 轮包另附 OpenBLAS、LAPACK、GCC 运行库例外及微软运行库条款 |
| [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | PIL 与 Pillow 贡献者 | MIT-CMU，内存图像解码与转换 |

[构建脚本](scripts/offline_licenses.py)将各组件许可原文和署名附在桌面版的 third_party/licenses 中，包含 LZ4、xxHash 和 Zstandard 的原生许可声明。NumPy 的 LICENSE.txt 列有动态 OpenBLAS、LAPACK、GCC 运行库例外及微软运行库条款。Pillow 附带的 FreeType 项目与 Independent JPEG Group 等署名见许可和同目录 README.txt。各库均按自身许可提供。

## 独立计算引擎

星系扫描和增压定位使用单独安装的 [NMS-Engine-CLI](https://github.com/Shawn407/NMS-Engine-CLI)。该引擎采用标准开源许可 GNU GPLv2（GPL-2.0-only），由 C++20 编写。它作为独立进程运行，通过标准输入输出按[公开 JSON/NDJSON 协议](https://github.com/Shawn407/NMS-Engine-CLI/blob/main/PROTOCOL.md)与主程序交换业务数据。桌面程序不加载引擎内的 DLL。

本仓库及 `NMS-Interceptor-Finder-v0.3.0.zip` 主程序包不包含该引擎、Unicorn 或其 Python 绑定。独立引擎及其使用的 Unicorn 2.1.4 随 `NMS-Engine-CLI-win64.zip` 提供，许可和署名见原包内的 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`。社区「解压即用版」在主程序 EXE 旁放置这个原始引擎 ZIP。分发整合包时，本项目在同一目录提供对应的 `NMS-Engine-CLI-source.zip`，其中包含上游源码归档和补丁。也可从[引擎发布页](https://github.com/Shawn407/NMS-Engine-CLI/releases/tag/v0.3.0)获取对应源码包。

本项目对原创作品的非商业条款不适用于独立引擎。重新分发引擎时须保留上游许可与版权声明，并遵守 [GPL 第 2 版](https://opensource.org/license/gpl-2-0)有关对应源码、构建和安装材料的要求。分开下载和通过独立进程通信本身不足以判定所有组合发布方式的许可兼容性。

### 开发者寄语

以下是作者对本项目分发方式的说明。

> 请开发者注意，NMS-Engine-CLI使用GPLv2协议，如果您也打算在自己项目加入坠毁点相关飞船的经纬度定位等本人原创实现，请阅读此协议相关条款：即使你的前端通过公开的 JSON/NDJSON 协议以独立进程方式调用本项目产物，只要你的安装包里附带了本引擎二进制文件等，就必须保留完整的 LICENSE、THIRD_PARTY_NOTICES.md 与原始出处说明，并在同一分发渠道同步提供对应版本的完整源码（含上游 Unicorn 归档与补丁）。开源是为了给用户提供透明的、可信的服务，有利于社区发展与进步，请您自觉遵守，让大家用得放心、玩的开心。如果为爱发电，那就做到最深处，让我们一起发现无人深空的美好。

## 桌面构建与测试

- [CPython](https://docs.python.org/3/license.html) 及标准库遵循 PSF 许可与历史许可。构建脚本取 [3.14.4 Windows embeddable x64](https://www.python.org/downloads/release/python-3144/)，保留 runtime/LICENSE.txt。SQLite、VC 运行库等依各自条款。构建所用 .NET Framework 编译器不随包提供。
- [Microsoft.Web.WebView2 1.0.4402.50](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) 的 SDK 按该版本 LICENSE.txt 中的 Microsoft 三条款 BSD 许可使用。构建只取 Core、WinForms 和 x64 Loader，附 WebView2-LICENSE.txt 与 WebView2-NOTICE.txt。已安装的 [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) 适用 Microsoft 自身条款，项目不分发浏览器。
- [可选测试依赖](requirements-dev.txt) 为 [Playwright 1.66.1](https://pypi.org/project/playwright/)（Microsoft，Apache-2.0，驱动含独立通知）、[greenlet 3.5.6](https://pypi.org/project/greenlet/)（MIT 与 PSF-2.0）和 [psutil 7.2.2](https://pypi.org/project/psutil/)（Giampaolo Rodolà，BSD-3-Clause）。测试使用本机 Edge。构建脚本不打包这些工具。Capstone 5.0.6（BSD-3-Clause）仅用于早期兼容性分析，运行和测试均不需要。

## 游戏权利

No Man’s Sky 及游戏内容属于 Hello Games 等权利人，本项目为独立粉丝工具。仓库与构建不附游戏程序、封包、模型、材质、贴图、音频、玩家存档或提取的游戏文件。名称、路径、兼容性校验值、字段偏移和测试数值仅用于标识与验证兼容性。

工坊读取已安装程序和资源，寻船与定位由独立进程在内存中模拟部分生成逻辑。请核对 [Hello Games 最终用户许可协议第 4 节](https://www.nomanssky.com/end-user-licence-agreement/) 及适用法律。该节对逆向、反汇编及衍生成果等设有限制和例外。只读、自购游戏或本项目许可均不能代替所需授权。使用和再分发前应分别核实权利。

---

## English

### Project license and scope

Copyright (c) 2026 Shawn407 and contributors

The desktop app is free of charge and Source-Available under [PolyForm Noncommercial 1.0.0](LICENSE) (SPDX identifier `PolyForm-Noncommercial-1.0.0`). This license covers the original code, documentation and the portions of the distribution the project has the right to license. Commercial use and resale are prohibited. Examples include selling the app or download links, charging for access, repackaging the app as a WeChat mini program funded by advertising or membership fees, and offering paid ship searches or location services.

If you distribute any part of the desktop app, give recipients the license text or its [official URL](https://polyformproject.org/licenses/noncommercial/1.0.0) and pass along all plain-text lines beginning with `Required Notice:` supplied by the licensor.

Upstream NMS Shipwright code retains its MIT license. The project’s noncommercial terms do not replace third-party licenses or change previously granted MIT rights. They grant no rights to game content, trademarks or third-party binaries.

### Materials in the source tree

This project began in its own repository and does not inherit NMS Shipwright’s Git history. It implements the workshop, scheduling, interface, project management and local storage. Parts of the code adapt the MIT-licensed `nms_procgen` module from [NMS Shipwright 1.9.1](https://github.com/S-T-0-7/NMS-Shipwright/tree/5b02525ce43e90ac3d16288b0f93e419cf4f4353), commit `5b02525ce43e90ac3d16288b0f93e419cf4f4353`.

Copyright (c) 2026 Shikhar Tiwari

The source tree and desktop build include the [full upstream copyright notice, license and author’s disclaimer](third_party/NMS-Shipwright/LICENSE).

| Location in this project | Origin, changes and use |
| --- | --- |
| `src/adapters/descriptor.py` | Descriptor parsing from `mbin.py`, adapted to accept explicit byte input with bounds checks |
| `src/engine/shapes/` | In-memory adaptations of `anim`, `gamefiles`, `gamemeta`, `generator`, `mbin`, `model3d`, `skin` and `textures` for local reading and previewing both ship types, without an on-disk game asset cache |
| `tests/fixtures/euclid.json` | Eight structured regression samples generated with NMS Shipwright, including addresses, seeds, part identifiers and numeric data. The app never uses these fixtures as search results. |

The front end uses HTML, CSS, JavaScript, WebGL and system fonts. It bundles no UI framework, web fonts, third-party icon set or remote scripts. The project draws its own illustrative offline glyphs. Their names and order refer to a [portal glyph chart](https://nomansskygame.wiki/tools/portal-glyphs/). The app reads native glyphs from the local installation at runtime.

The project link in the header uses the original white Invertocat SVG from [GitHub’s official logo package](https://brand.github.com/GitHub_Logos.zip). The logo belongs to GitHub and links only to the project’s GitHub page. The [GitHub brand guidelines](https://brand.github.com/foundations/logo) apply. The desktop app’s PolyForm license does not cover this logo.

### Workshop and local resource readers

The [dependency list](requirements.txt) pins packages and SHA-256 digests for Windows x64 with CPython 3.12 and 3.14. The desktop app embeds CPython 3.14.4. The [build script](scripts/package.py) selects the following libraries from verified upstream packages and includes them under `runtime/Lib/site-packages`. The workshop and blueprint browser work independently of the calculation engine. Temporary build-machine paths have been removed from NumPy’s autogenerated configuration. This affects only the build information shown to users.

| Component | Author or project | License and use |
| --- | --- | --- |
| [pefile 2024.8.26](https://pypi.org/project/pefile/2024.8.26/) | Ero Carrera | MIT, PE file parsing |
| [hgpaktool 1.1.3](https://pypi.org/project/hgpaktool/1.1.3/) | monkeyman192 | MIT, game archive reading |
| [lz4 4.4.5](https://pypi.org/project/lz4/4.4.5/) | Steeve Morin and contributors | BSD-3-Clause, decompression. Native LZ4 1.9.4 and xxHash use BSD-2-Clause. |
| [zstandard 0.26.0](https://pypi.org/project/zstandard/0.26.0/) | Gregory Szorc and contributors | BSD-3-Clause, decompression. Native Zstandard 1.6.0 is used under its BSD license option. |
| [NumPy 2.6.0](https://pypi.org/project/numpy/2.6.0/) | NumPy Developers and included library rights holders | BSD-3-Clause, 0BSD, MIT, CC0-1.0 and other terms for matrix, color and mesh operations. The Windows wheel includes notices for OpenBLAS, LAPACK, the GCC Runtime Library Exception and Microsoft runtime terms. |
| [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | PIL and Pillow contributors | MIT-CMU, image decoding and conversion in memory |

The [license collection script](scripts/offline_licenses.py) places component licenses and attributions under `third_party/licenses` in the desktop build, including the native LZ4, xxHash and Zstandard notices. NumPy’s `LICENSE.txt` lists the dynamically linked OpenBLAS, LAPACK, GCC runtime exception and Microsoft runtime terms. See Pillow’s license and the accompanying `README.txt` for credits including the FreeType Project and Independent JPEG Group. Each library is distributed under its own terms.

### Standalone calculation engine

System scans and slot location use [NMS-Engine-CLI](https://github.com/Shawn407/NMS-Engine-CLI), a separately installed open-source C++20 program licensed under GNU GPLv2 (GPL-2.0-only). The engine runs in a separate process. It exchanges high-level tasks and results with the app over standard input and output using a [public JSON/NDJSON protocol](https://github.com/Shawn407/NMS-Engine-CLI/blob/main/PROTOCOL.md). The desktop app does not load the engine’s DLLs.

This repository and the standalone desktop archive `NMS-Interceptor-Finder-v0.3.0.zip` contain no engine executable, Unicorn binary or Python binding for Unicorn. The engine and Unicorn 2.1.4 ship in `NMS-Engine-CLI-win64.zip`. Its `LICENSE` and `THIRD_PARTY_NOTICES.md` contain the relevant terms and credits. The community all-in-one edition places the intact runtime ZIP beside the desktop EXE. When distributing that edition, this project provides `NMS-Engine-CLI-source.zip`, including upstream source archives and patches, in the same distribution folder. The matching source package is also available from the [engine release page](https://github.com/Shawn407/NMS-Engine-CLI/releases/tag/v0.3.0).

The desktop project’s noncommercial terms do not apply to the standalone engine. When redistributing the engine, preserve upstream copyright and license notices and follow [GPL version 2](https://opensource.org/license/gpl-2-0), including the requirements covering corresponding source and build and installation scripts. Separate downloads and communication between processes alone cannot settle license compatibility for every combined distribution.

#### A message from the developer

The following note explains my distribution practice.

> **Notice to Developers:** `NMS-Engine-CLI` is licensed under **GNU GPLv2**. If you plan to integrate my original implementations—such as offline crash-site ship coordinate (latitude/longitude) locating—into your own project, please read the license terms carefully: even if your frontend invokes this engine as a separate process via the public JSON/NDJSON protocol, as long as your distribution package bundles the engine binaries, you must retain the complete `LICENSE`, `THIRD_PARTY_NOTICES.md`, and original attribution, and provide the complete corresponding source code (including the upstream Unicorn archive and patches) through the same distribution channel. Open source exists to provide players with transparent, trustworthy tools and to move the community forward. Please respect these terms so everyone can use the tools with peace of mind and enjoy the game. If you are building out of love for the game, go all the way—let's discover the beauty of *No Man's Sky* together.

### Desktop build and testing

- [CPython](https://docs.python.org/3/license.html) and its standard library use the PSF license and applicable historical licenses. The build uses the [3.14.4 Windows embeddable x64 package](https://www.python.org/downloads/release/python-3144/) and retains `runtime/LICENSE.txt`. SQLite, the Visual C++ runtime and other components retain their own terms. The .NET Framework compiler used at build time is excluded from the distribution.
- The [Microsoft.Web.WebView2 1.0.4402.50 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) uses the Microsoft three-clause BSD license in that version’s `LICENSE.txt`. The build includes only Core, WinForms and the x64 Loader with `WebView2-LICENSE.txt` and `WebView2-NOTICE.txt`. An installed [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) remains subject to Microsoft’s own terms. The project does not distribute a browser.
- [Optional test dependencies](requirements-dev.txt) include [Playwright 1.66.1](https://pypi.org/project/playwright/) (Microsoft, Apache-2.0, with separate driver notices), [greenlet 3.5.6](https://pypi.org/project/greenlet/) (MIT and PSF-2.0) and [psutil 7.2.2](https://pypi.org/project/psutil/) (Giampaolo Rodolà, BSD-3-Clause). The tests use the installed Edge browser. These tools are excluded from desktop builds. Capstone 5.0.6 (BSD-3-Clause) was used only in early compatibility analysis. Neither the app nor its tests require it.

### Game rights

*No Man’s Sky* and its content belong to Hello Games and the respective rights holders. This is an independent fan project. The source tree and builds include no game executables, game archives, models, materials, textures, audio, player saves or extracted game files. Names, resource paths, checksums, field offsets and test values identify and verify compatibility.

The workshop reads installed program and resource files. A separate process simulates selected generation logic in memory for searches and location scans. Review [section 4 of the Hello Games end-user license agreement](https://www.nomanssky.com/end-user-licence-agreement/) and applicable law. That section addresses restrictions and exceptions relating to reverse engineering, disassembly and derivative works. Read-only use, game ownership and this project’s license do not, by themselves, confer any other permission you may need. Check the rights applicable to your use and to redistribution separately.
