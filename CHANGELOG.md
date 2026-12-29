# 版本说明

## v1.5.0（2026-12-29）

- 同时支持 Windows 与 Linux Multiwfn 源包：按 `Multiwfn.vfproj`/`Makefile` 自动识别目标平台，也允许用 `--platform` 显式指定。
- 新增 Linux 源包基线 `project-baseline-linux.json`；Windows 继续使用 `project-baseline.json`，两份基线分别保留各自的版本差异。
- 源文件编码改为按目标平台选择：Windows 默认 GBK（CP936，无 BOM），Linux 默认 UTF-8（无 BOM）；仍可显式覆盖编码。
- Linux 目标不再套用 Windows 的 80 字节兼容性限制，现有词条表可直接用于 Linux；Windows 目标保留原有字节校验。
- `apply`、`restore` 的下一步构建提示会按目标平台显示 Visual Studio 或 `make`/`make noGUI` 命令。

**支持Multiwfn版本：2026.12.26(win)/2026.12.28(linux)**

本补丁用于对 Multiwfn 的英文屏幕提示做可逆的简体中文本地化。它位于 Multiwfn 项目目录之外，只通过 Python 命令行运行；应用前校验原始英文文件哈希，还原时使用原始字节备份。

## 兼容性与环境

- 适用源包：`Multiwfn_2026.12.26_src_Win64`；`Multiwfn_2026.12.28_src_Linux`；基准固定为 67 个文件，源文件须与 [project-baseline.json](project-baseline.json) 一致。
- 测试环境：Windows x64、Visual Studio Community 2026 18.13.2、Intel Fortran ifx 2026.3.0、Python 3.10.15。
- 运行依赖：仅 Python 标准库；补丁本身不访问网络，不依赖第三方包。
- 源码编码：默认 GBK（CP936，无 BOM）；可用 `--source-encoding utf-8-sig` 为 UTF-8 环境重建。
- 源包版本不同或文件被手工改动时，默认拒绝应用，不会把未验证的版本当作同一基线处理。

## 标点与排版

- 所有本地化屏幕字符串统一使用英文/ASCII 标点：句读符号后为一个空格，括号、方括号、双引号保持紧贴内容并在与中文相邻时于外侧留空格。
- 10,241 条词条已全部规范化，7,683 条发生变化；词条表无非 ASCII 标点残留。
- 数字列表、小数、文件名/扩展名、路径、URL、科学缩写中的技术标点保持原样；Fortran 格式串仅改引号内文本，不改编辑描述符。
- 新增 `multiwfn_i18n/punctuation.py` 作为规范化规则与测试基准。

## 全界面词条

- 外置词条表 10,241 条，其中 329 条人工校订核心、8,334 条批量翻译的提示/菜单/标题、1,578 条格式串内嵌标签译文。
- 命中由 45 个文件、1,879 处增至 51 个文件、12,929 处；普通提示/菜单类字面量覆盖约 86.6%，全部非空显示字面量约 68.5%。
- 词法分析新增识别 `call menutitle(...)` 的标题字符串。
- 加入计算化学术语的上下文修订、参考文献/作者/DOI/期刊保护，以及格式串“去引号文本后的骨架一致”校验。
- 已知限制：批量译文是机器翻译初稿加规则修订，结果表格格式标签覆盖约 33.1%，仍需人工按领域习惯精修；原源包中的中文注释未改动。

### 编码修复

- 默认源文件编码由 UTF-8 BOM 改为 **GBK（CP936，无 BOM）**，匹配简体中文 Windows 的 Visual Studio、ifx 默认 ANSI 解释及中文控制台默认代码页。
- 新增 `--source-encoding {gbk,utf-8-sig}`；GBK 模式会对无法编码的译文在写入前报错。
- 字节预算改为按所选源文件编码计算；状态清单记录 `source_encoding`；还原仍按原始字节，不依赖编码选项。
- 修复 `merge("Yes","No ",...)` 等要求等长字符参数的位置，默认译法保证对应中文等长。

## 变更与升级提示

- 旧版本曾把词条或源码保存为 UTF-8 或带中文标点；升级到 v1.4.0 时请使用整套新补丁目录，不要只替换脚本而保留旧词条表。
- 若目标项目正由旧版补丁保持“已应用”状态，请先运行新版 `python .\patch.py restore --project-dir <项目目录>` 还原为英文基准，再运行 `apply`。
- 若 Visual Studio 仍打开旧文件缓冲区，请重新加载，不要用旧内容覆盖磁盘。
- 更详细的使用说明、编码规则和验证记录见 [README.md](README.md) 与 [VERIFICATION.txt](build-evidence/VERIFICATION.txt)。
