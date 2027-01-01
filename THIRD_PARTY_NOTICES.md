# 第三方组件与分发范围

## 项目授权范围

Copyright (c) 2026 Shawn407 and contributors

本版本的原创代码、文档及整体发行版中项目方有权许可的部分按 [CC BY-NC-SA 4.0](LICENSE)（署名、非商业性使用、相同方式共享）提供。工具永久免费，严禁商业倒卖、收费使用、套壳广告变现和有偿代寻船、代定位。项目说明与[协议正文](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.txt)分列，不增设许可限制。

NMS Shipwright 的上游代码保留原 MIT 许可。本项目的非商业条款不替代原有的第三方许可，不改变此前已授予的 MIT 权利，也不授予游戏内容、商标或第三方二进制的权利。

## 随源码提供

本项目独立建仓，未继承 NMS Shipwright 的仓库历史。工坊、调度、界面、项目和本地数据管理由本项目实现。部分文件确实改编自 [NMS Shipwright 1.9.1](https://github.com/S-T-0-7/NMS-Shipwright/tree/5b02525ce43e90ac3d16288b0f93e419cf4f4353) 的 nms_procgen 模块，参考提交为 5b02525ce43e90ac3d16288b0f93e419cf4f4353。该来源按 MIT 授权。

Copyright (c) 2026 Shikhar Tiwari

[完整版权、许可原文与原作者声明](third_party/NMS-Shipwright/LICENSE) 随源码、引擎安装副本和桌面构建一起保留。

| 本项目位置 | 来源、修改与用途 |
| --- | --- |
| src/adapters/descriptor.py | mbin.py 的描述树解析，改为显式字节输入，增加边界检查 |
| src/engine/shapes/ | anim、gamefiles、gamemeta、generator、mbin、model3d、skin、textures 的内存适配，仅开放拦截机入口，取消磁盘素材缓存 |
| src/engine/systems/ | emu、systemgen 及 exeaddr 的全局项定位逻辑。固定支持版本，仅记录必要的数值偏移。原来的游戏代码字节特征表未引入。emu.py 的通用复制、填充及取整例程是上游手写实现 |
| src/engine/galaxy.py 与本地读取接口 | 参考上游星系生成和地址格式。按天体核对生态，使用进程内资源和受限本机管道 |
| tests/fixtures/euclid.json | 用该工具生成的 8 组结构化回归样本，含地址、种子、部件标识及数值。仅作测试，程序不从中取搜索结果 |

前端使用原生 HTML、CSS、JavaScript、WebGL 与系统字体。没有捆绑前端框架、网络字体、第三方图标包或远程脚本。离线示意符文由本项目绘制，名称和编号参考[传送门符文表](https://nomansskygame.wiki/tools/portal-glyphs/)。真实图形只在运行中从本机读取。

顶部项目链接使用 GitHub 官方[标识包](https://brand.github.com/GitHub_Logos.zip)中的白色 Invertocat（原始 SVG）。该标识归 GitHub 所有，仅用于链接本项目的 GitHub 页面，遵循 [GitHub 品牌使用说明](https://brand.github.com/foundations/logo)，不在本项目 CC BY-NC-SA 4.0 的授权范围内。

## 本机单独安装的读取引擎

[开发者依赖清单](requirements.txt) 固定 Windows x64 与 CPython 3.12 适用的轮包和 SHA-256。桌面包包含项目自身的只读引擎源码及已注明来源的 MIT 上游代码。Git 跟踪的文件与桌面主包均不含下表七项外部依赖的源码、轮包或二进制。

桌面版的[一键安装器](src/adapters/bootstrap.py) 复用主包中的 CPython 3.14.4 嵌入式运行库。在线配置从清华、阿里云、腾讯云、中科大镜像和 PyPI 依次尝试下载，离线配置读取与此版本配套的组件 ZIP 或原版轮包。两种方式都以程序内置清单为准，校验运行库、引擎源码和各轮包的长度与 SHA-256。轮包和随附的许可文件安装到独立本机目录。

下表按对应版本的元数据、随包许可及上游核心声明核对。

| 依赖 | 权利人或项目 | 许可及用途 |
| --- | --- | --- |
| [Unicorn 2.1.4](https://www.unicorn-engine.org/) | Unicorn Engine 开发者及各上游权利人 | [核心 GPLv2](https://github.com/unicorn-engine/unicorn#license)，Python 包元数据标注 BSD。隔离内存计算，不能把绑定层标注套用到核心 |
| [pefile 2024.8.26](https://pypi.org/project/pefile/2024.8.26/) | Ero Carrera | MIT，读取 PE 格式 |
| [hgpaktool 1.1.3](https://pypi.org/project/hgpaktool/1.1.3/) | monkeyman192 | MIT，读取资源封包 |
| [lz4 4.4.5](https://pypi.org/project/lz4/4.4.5/) | Steeve Morin 等 | BSD-3-Clause。原生 LZ4 1.9.4 与 xxHash 采用 BSD-2-Clause，解压 |
| [zstandard 0.26.0](https://pypi.org/project/zstandard/0.26.0/) | Gregory Szorc 等 | BSD-3-Clause。原生 Zstandard 1.6.0 采用 BSD 许可选项，解压 |
| [NumPy 2.6.0](https://pypi.org/project/numpy/2.6.0/) | NumPy Developers 及内含库权利人 | BSD-3-Clause、0BSD、MIT、CC0-1.0 等，矩阵、颜色和网格运算。Windows 轮包另附 OpenBLAS、LAPACK、GCC 运行库例外及微软运行库条款 |
| [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | PIL 与 Pillow 贡献者 | MIT-CMU，内存图像解码与转换 |

### 独立离线组件包

[独立构建脚本](scripts/build_offline_pack.py) 另行生成 NMS-Engine-Offline-Pack-win64.zip。[许可材料脚本](scripts/offline_licenses.py) 只在生成这个 ZIP 时使用。第三方组件各自按原许可提供，不附加本项目的非商业限制。再分发请保留原版轮包以及以下两组材料。

- **licenses/** 收录各组件的许可和署名，含 Unicorn 核心 GPLv2、接口头文件所列 LGPL2、QEMU 声明和原生库许可。NumPy 轮包的 LICENSE.txt 标明动态 OpenBLAS 采用 BSD-3-Clause，LAPACK 采用 BSD-3-Clause-Open-MPI，GCC 运行库附带运行库例外，另有 Microsoft Visual Studio Distributable Code 条款。Pillow 内含的 FreeType 项目和 Independent JPEG Group 等署名见随附说明。
- **sources/** 收录 [PyPI 发布的 Unicorn 2.1.4 原始源码包](https://pypi.org/project/unicorn/2.1.4/#files)，其中含核心、QEMU、接口、Python 绑定、CMake 配置及安装脚本，另附[同版本的编译说明](https://github.com/unicorn-engine/unicorn/blob/2.1.4/docs/COMPILE.md)和常量生成器原文。脚本核验归档摘要，并对比轮包与源码包中的绑定及接口。未验证重新编译的 DLL 与上游轮包逐字节相同。

**分发边界。** [GPL 第 2 版第 3、6 条](https://opensource.org/license/gpl-2-0)涉及二进制再分发时的对应源码、构建和安装材料及不得额外限权等要求。引擎的 systems/emu.py 及增压定位的 grid、inventory、locator 模块在运行时使用 Unicorn。进程分离或分成两个下载包本身不能保证许可兼容。请勿将已安装环境、轮包或含 Unicorn 核心的组合程序作为本项目的非商业发行版分发。改变打包、组合或提供方式时，请重新核对各项许可、提供对应源码的方式及组合后的适用范围。

## 桌面构建与测试

- [CPython](https://docs.python.org/3/license.html) 及标准库遵循 PSF 许可与历史许可。构建脚本取 [3.14.4 Windows embeddable x64](https://www.python.org/downloads/release/python-3144/)，保留 runtime/LICENSE.txt。SQLite、VC 运行库等依各自条款。构建所用 .NET Framework 编译器不随包提供。
- [Microsoft.Web.WebView2 1.0.4402.50](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) 的 SDK 按该版本 LICENSE.txt 中的 Microsoft 三条款 BSD 许可使用。构建只取 Core、WinForms 和 x64 Loader，附 WebView2-LICENSE.txt 与 WebView2-NOTICE.txt。已安装的 [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) 适用 Microsoft 自身条款，项目不分发浏览器。
- [可选测试依赖](requirements-dev.txt) 为 [Playwright 1.66.1](https://pypi.org/project/playwright/)（Microsoft，Apache-2.0，驱动含独立通知）、[greenlet 3.5.6](https://pypi.org/project/greenlet/)（MIT 与 PSF-2.0）和 [psutil 7.2.2](https://pypi.org/project/psutil/)（Giampaolo Rodolà，BSD-3-Clause）。测试使用本机 Edge。构建脚本不打包这些工具。Capstone 5.0.6（BSD-3-Clause）仅用于早期兼容性分析，运行和测试均不需要。

## 游戏权利

No Man’s Sky 及游戏内容属于 Hello Games 等权利人，本项目为独立粉丝工具。仓库与构建不附游戏程序、封包、模型、材质、贴图、音频、玩家存档或提取的游戏文件。名称、路径、兼容性校验值、字段偏移和测试数值仅用于标识与验证兼容性。

真实功能会读取已安装程序和资源，在独立进程的内存里模拟部分生成逻辑。请核对 [Hello Games 最终用户许可协议第 4 节](https://www.nomanssky.com/end-user-licence-agreement/) 及适用法律。该节对逆向、反汇编及衍生成果等设有限制和例外。只读、自购游戏或本项目许可均不能代替所需授权。使用和再分发前应分别核实权利。
