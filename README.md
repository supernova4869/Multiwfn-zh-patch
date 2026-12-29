# Multiwfn 屏幕提示中文补丁

这是一个位于 `Multiwfn` 项目目录之外的可逆本地化补丁。它按外置词条表，把 Fortran 中输出到屏幕的英文提示替换为简体中文；还原时使用补丁自己保存的英文原文备份，不依赖修改后的词条表。

**当前版本：v1.5.0（2026-12-29）**。版本历史、各版变更与兼容性说明见 [CHANGELOG.md](CHANGELOG.md)；运行 `python .\patch.py --version` 也可查看当前版本号。

支持两类目标源包：Windows 的 `Multiwfn_2026.12.26_src_Win64` 和 Linux 的 `Multiwfn_2026.12.28_src_Linux`。补丁根据目录中的 `Multiwfn.vfproj`/`Multiwfn.slnx` 与 `Makefile` 自动识别目标平台，并选用对应的原始文件基线和默认源编码；也可用 `--platform windows|linux` 明确指定。要修改的项目目录必须在命令行中通过必填参数 `--project-dir` 明确传入，补丁不暗含默认目标。

## 快速使用

在 Windows 命令提示符或 PowerShell 中进入本目录，执行：

```powershell
$project = 'F:\Programming\Fortran\Multiwfn'

python .\patch.py check --project-dir $project                        # 只校验并预览命中数
python .\patch.py apply --project-dir $project --dry-run              # 只预览中文转换
python .\patch.py apply --project-dir $project                        # 应用中文补丁
python .\patch.py status --project-dir $project                       # 查看中/英文状态
python .\patch.py restore --project-dir $project                      # 逐字节还原为英文
```

在 Linux shell 中执行相同功能：

```bash
project=/path/to/Multiwfn_2026.12.28_src_Linux

python3 ./patch.py check --project-dir "$project"
python3 ./patch.py apply --project-dir "$project" --dry-run
python3 ./patch.py apply --project-dir "$project"
python3 ./patch.py status --project-dir "$project"
python3 ./patch.py restore --project-dir "$project"
```

功能入口就是可直接交给 Python 执行的 `patch.py`，不提供 `.cmd`、`.bat` 或其他命令包装器，也不需要先安装本补丁。

`--project-dir` 对 `apply`、`restore`、`status`、`check` 四个动作都是必填项，可指向当前项目或另一份同版本的 Multiwfn 工作副本。例如只检查另一个目录：

```powershell
python .\patch.py check --project-dir 'D:\work\Multiwfn-copy'
```

`--target` 保留为 `--project-dir` 的兼容别名，推荐统一使用 `--project-dir`。目录名有空格时按 PowerShell 规则加引号。

`apply` 或 `restore` 之后需要重新编译。Windows 目标在 Visual Studio 中重新生成 `Release|x64`；Linux 目标在项目目录运行 `make`（无图形界面版本运行 `make noGUI`）。补丁只改源代码，不会直接修改程序文件。

## 源文件编码

默认源文件编码取决于目标平台，而不是运行补丁的机器：Windows 目标写成 **GBK（CP936/ANSI，无 BOM）**，与 Visual Studio、Intel Fortran 和中文 Windows 控制台一致；Linux 目标写成 **UTF-8（无 BOM）**，与 Linux 上的 Fortran 编译器和终端一致。命令会明确显示实际采用的编码。

早先的补丁固定写成带 BOM 的 UTF-8：文件本身是合法 UTF-8，但编译后的程序会输出 UTF-8 字节，与默认 CP936 控制台/原工程的 ANSI 使用习惯不一致，表现为中文编码异常。现在默认的 GBK 输出已修复这一点；原补丁遗留的 UTF-8 文件可先 `restore` 再 `apply`。

需要覆盖平台默认值时，可显式选择 `gbk`、`utf-8` 或 `utf-8-sig`，例如在 Windows 构建中使用带 BOM 的 UTF-8：

```powershell
python .\patch.py apply --project-dir $project --source-encoding utf-8-sig
```

`--source-encoding auto` 为默认值：Windows 选 `gbk`，Linux 选无 BOM 的 `utf-8`。源文件编码与映射表编码是两回事：外置词条表始终是 UTF-8 CSV。GBK 模式要求译文可由 CP936 表示；若某条译文含 GBK 不支持的字符（例如 Emoji 或 `ö`），`apply` 会在写入任何文件前报错并指出该字符，此时可改词条或改用 UTF-8。原英文备份始终保存原始字节，`restore` 不依赖源文件编码选项。

## 外置词条表

默认读取 `mappings/zh-CN.csv`，可用 `--mapping 你的文件.csv` 指定另一份词条表。文件为带 UTF-8 BOM 的 CSV，可用 Excel 或文本编辑器编辑，四列缺一不可：

| 列名 | 含义 |
|---|---|
| `id` | 词条的唯一编号，只用于报告和校验 |
| `english` | 原始英文显示字面量的**解码后**内容，包含首尾空格；不要写 Fortran 的两端引号或双写引号 |
| `chinese` | 对应的中文显示内容；Fortran 引号转义由补丁自动处理 |
| `note` | 备注，可留空 |

例如，源代码中的 `"Input ""q"" can return"` 在 `english` 列写作 `Input "q" can return`，默认 `chinese` 列写作 `输入 "q" 可返回`。

默认词条表已扩充到 **10,241 条**，在 Windows 2026.12.26 源包中命中 **51 个文件、12,929 处**字面量；在 Linux 2026.12.28 源包中命中 **51 个文件、12,920 处**。其中 329 条是人工校订的核心词条，8,334 条是批量翻译的交互提示/菜单/状态/错误信息（含 `menutitle` 子菜单标题），1,578 条是保留 Fortran 描述符不变的格式串标签译文。按 Windows 源包原始字面量出现次数统计，非空显示字面量覆盖约 **68.5%**；普通 `write(*,*)` 提示/菜单类字面量覆盖约 **86.6%**。批量译文是针对计算化学语境做过术语修订的机器翻译初稿，不等同于全量人工精校；结果表格中的大量数值/单位格式标签仍未翻译（格式化字面量覆盖约 33.1%），作者、期刊、DOI、参考文献有意保留原文。未命中的英文保持原样输出。同一个英文词条出现多次时全部替换；同一个英文原文只能有一行，需要改译法时直接改对应行的 `chinese`，不要新增重复行。可用 `note` 列的“高频提示/状态/结果标签”“主界面/菜单/交互提示”“批量翻译…”区分来源。

`english` 既可以是独立的输出文本，也可以是包含文本标签的完整 Fortran 格式串。例如默认表中的：

```text
(' Current value:',i3)
```

译为：

```text
(' 当前值: ',i3)
```

编辑格式串词条时必须保留所有编辑描述符、引号和逗号，只改人可读的文本。不要将 `(a)` 这类纯格式描述符当作提示翻译。

Windows 目标会校验每条译文的字节数：`chinese` 不得超过 `max(english 的字节数, 40)`。这项检查针对 Intel Fortran 在 CP936 环境下的 80 字节列表输出折行行为，避免换行落在多字节汉字内部。Linux 目标不套用这项 Windows 专用限制，因此现有 10,241 条词条用于 UTF-8 时无需重写成另一份表。未满足 Windows 兼容预算时，`apply` 会指出 CSV 行并拒绝生成可能乱码的程序。

## 标点规范

所有被本地化的屏幕字符串统一使用 **英文/ASCII 标点**，不使用中文全角标点。具体规则：

- `：` `，` `。` `！` `？` `；` `、` 分别改为 `: ` `, ` `. ` `! ` `? ` `; ` `, `，即英文标点后恰好一个空格。
- `……` / `…` 改为 `... `；`——` / `—` 改为 `-- `；全角括号、引号、方括号改为 ASCII 的 `()`、`""`、`[]`。
- 句读类英文标点若后面缺空格则补一个空格，例如 `错误：找不到文件，请重试！` → `错误: 找不到文件, 请重试! `，`加载完成！` → `加载完成! `。
- 括号、方括号和双引号保持英文写法并紧贴其中内容，在相邻中文处留外部空格，例如 `使用（默认）值` → `使用 (默认) 值`，`输入“q”可返回` → `输入 "q" 可返回`，`功能(第1部分)完成` → `功能 (第1部分) 完成`。
- 数字列表、小数、版本号、文件名/扩展名、路径、URL、科学缩写中的标点属于技术语法，不强行加空格，例如 `1,3-6,8`、`3.14`、`settings.ini`、`a.u.`、`Gaussian`、`Multiwfn` 保持可用。
- 格式串只规范化引号内的可读文本，例如 `(' 当前值：',i3)` → `(' 当前值: ',i3)`；外部 `('`、逗号、`i3` 等描述符原样保留。

当前 [zh-CN.csv](mappings/zh-CN.csv) 的 10,241 条 `chinese` 字段均通过“无非 ASCII 标点”检查，7,683 条词条因此发生变化。程序实际输出中，本地化文本行也均通过该检查；仅两条有意保留的英文参考文献中含有原 ASCII 范围外的连接号 `–`，它们不属于中文译文、未被改写。源代码里原有的中文注释不属于屏幕提示，不在补丁修改范围。

要验证自己的词条：先运行 `python .\patch.py check --project-dir $project --strict`。如果有 `english` 与当前版本中任何可显示字面量都不完全相同，会列出未命中的 `id` 并返回非零。`english` 必须精确匹配，包括大小写、标点和首尾空格。

## 转换边界与还原保证

- 只处理源程序输出到标准输出（`write(*,...)`、`write(6,...)`、`print`）的字符字面量，以及经内置 `menutitle(...)` 辅助子程序显示的第一个参数中的字符串字面量；写数据文件（如 `write(10,...)`）和 `call other_helper(...)` 的文本不会被改，避免破坏输出或误改数据。
- 注释、变量名、内部字符串比较，以及 `advance="no"` 等非格式控制参数不会被词条匹配。对格式串，补丁的词法分析只替换引号内的可读标签并逐个重建整条格式，保留括号、`i5`/`f12.6`/`a` 等编辑描述符和数字占位；重建前后还会比较格式骨架是否一致。格式串中不翻译的短缩写/单位保持原样。作者名、期刊名、DOI、参考文献经规则识别后保持原文，避免通用机器翻译把人名和刊名译错。
- 不修改 `.vfproj`、`Makefile`、编译选项、结果数值或任何源包目录。实际只改命中的 `.f90` 文件，并按实际源编码重新编码整个文件；Windows 默认 GBK/CP936 无 BOM，Linux 默认 UTF-8 无 BOM，也可选 UTF-8 BOM。未命中的文件保持原始字节。
- 应用前按目标平台对应的 `project-baseline.json` 或 `project-baseline-linux.json` 校验全部原始文件哈希，目标不匹配就拒绝写入，不会把已翻译、已修改或平台与基准不符的项目再翻译一次。
- 被修改文件的原始字节保存在补丁目录下 `.state/backup`，索引在 `.state/applied.json`。还原前核对当前文件哈希；如果应用后你又手工改过源码，`restore` 会拒绝覆盖并报告冲突。`restore` 成功后逐文件校验原始哈希，再删除状态目录。
- 修改词条后要重新生成补丁：先 `restore` 回英文，再 `apply`。已经应用时 `apply` 会拒绝重复执行。还原不读取 CSV，所以即使词条表被改坏或删除，仍可凭状态目录还原。
- `--project-dir 路径` 是必填的项目目录参数；`--state-dir 路径` 可把备份放到其他位置。默认状态目录位于本补丁内，不在目标目录内。

## 文件说明

| 路径 | 用途 |
|---|---|
| `patch.py` | 命令行入口 |
| `multiwfn_i18n/fortran_io.py` | 轻量 Fortran free-form 词法分析，找出输出到 stdout 的字符串并保留精确源位置 |
| `multiwfn_i18n/engine.py` | CSV 校验、哈希基准、事务式写入、备份与还原 |
| `multiwfn_i18n/cli.py` | `apply`、`restore`、`status`、`check` 命令 |
| `mappings/zh-CN.csv` | 外置可编辑词条映射表 |
| `project-baseline.json` | Windows 2026.12.26 源包原始文件的 SHA-256 基准 |
| `project-baseline-linux.json` | Linux 2026.12.28 源包原始文件的 SHA-256 基准 |
| `tests/` | 标准库 `unittest` 测试，覆盖词法、引号、续行、编码、回滚、拒绝篡改、还原 |
| `dist/zh-CN/` | 已经构建并验证的中文版 `Multiwfn.exe` 及其配套 OpenMP 运行时 |
| `build-evidence/` | 中文版和还原英文版的实际编译日志、退出验证输出及哈希 |

## 已完成的往返验证

v1.5.0 在 Linux 2026.12.28 源包上完成了完整往返：`check` 校验 75 个平台基准文件，命中 51 个源码文件、共 12,920 处；`apply` 后 51 个源码文件均为无 BOM UTF-8，`status` 核对映射和受管文件均通过；`restore` 后 51 个文件逐字节恢复，整棵源码目录 77 个文件的 SHA-256 与操作前一致，状态目录自动清理。本次验证环境未安装 Intel Linux 编译器，因此未在 Linux 源包上执行最终编译。

以下为 Windows 版 v1.4.1 在真实 `Multiwfn` 目录上的历史验证记录（当时目录处于已应用的中文 GBK 状态）：

1. `apply`（默认 GBK）后 51 个源文件均为无 BOM 的 CP936/GBK 字节，严格 GBK 解码成功；其余文件及源包目录不动。Visual Studio `Release|x64` 重新生成成功，0 错误、0 警告。中文版用 `smoke-water.xyz` 分别在命令行传路径、从标准输入填路径两种方式进入主菜单并退出，退出码均为 0；捕获 stdout 严格按 GBK 解码成功、无替换字符、无非 ASCII 标点（原英文参考文献除外）。两种启动路径分别有 43、46 个非空输出行，其中 41、44 行含中文（其余两行为有意保留的英文论文引用）。实走主菜单的“其他功能”三个子菜单分别 90、88、82 行输出，含中文 88、86、80 行（97.6%–97.8%，不含中文的仍只有两条论文引用），退出码均为 0且无乱码；标题和条目可见 `: `、`, `、`! `、`? `、`... ` 等英文标点格式。
2. `restore` 后 51 个写入文件逐字节恢复；67 个基准文件的 SHA-256 全部一致，状态目录自动清理。再次 `apply` 生成的 51 个源文件哈希与首次该版应用完全相同。
3. 已归档的 `dist/zh-CN/Multiwfn.exe` 为 39,961,088 字节，SHA-256 `18E41194FD335DE86F173643FE5992DB37FE64D3D3FEC74C1126C378A677B9B2`。它与当前 `Multiwfn\x64\Release\Multiwfn.exe` 相同，都是本次 GBK 中文构建的产物；该目录和 `dist/zh-CN` 下的 `libiomp5md.dll` 是配套运行时。

**2026-12-29 下午状态恢复**：用户误删 `.state/backup` 后，从原始源包重建已校验的备份并执行 `restore`，当前 67 个基准文件全部为英文原文，`.state` 已清除，`status` 显示“英文原文；中文补丁尚未应用”。`x64\Release\Multiwfn.exe` 仍是恢复前的中文构建，本次未重编译；如需英文 exe 请在 Visual Studio 重新生成。完整事实与只读核验见 [恢复记录](build-evidence/recovery-2026-12-29/RECOVERY.txt)。

若 Visual Studio 在执行 `apply` 前已打开旧的 UTF-8 版本源文件，看到文件被外部修改的提示时应选择“重新加载”，不要保存旧缓冲区，否则会把旧编码写回磁盘。

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

当前为 53 项测试（包含平台自动识别、Linux UTF-8 往返、7 项标点规范化测试及命令行版本号测试）。仅依赖 Python 标准库。Windows 历史构建环境为 Python 3.10.15、Visual Studio 18.13.2 和 Intel ifx 2026.3.0；Linux 往返验证也在 Python 标准库环境完成。
