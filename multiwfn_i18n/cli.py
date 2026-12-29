"""Command-line interface for the reversible Multiwfn Chinese patch."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .engine import (
    MappingError,
    SOURCE_ENCODINGS,
    PatchEngine,
    PatchError,
    load_mapping,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="patch.py",
        description="Multiwfn 屏幕提示中文补丁：按外置词条表转换，并可逐字节还原英文。",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"Multiwfn-zh-patch {__version__}",
    )
    parser.add_argument(
        "action",
        choices=("apply", "restore", "status", "check"),
        help="apply=转为中文；restore=还原英文；status=查看状态；check=只检查映射和命中数",
    )
    parser.add_argument(
        "--project-dir",
        "--target",
        dest="project_dir",
        type=Path,
        required=True,
        metavar="DIR",
        help="要修改或查看的 Multiwfn 项目目录（必填；--target 为兼容别名）",
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=None,
        help="外置 CSV 词条表；默认 mappings/zh-CN.csv",
    )
    parser.add_argument("--baseline", type=Path, default=None, help="原始英文文件基准 JSON")
    parser.add_argument("--state-dir", type=Path, default=None, help="补丁状态及英文备份目录")
    parser.add_argument(
        "--source-encoding",
        choices=SOURCE_ENCODINGS,
        default="gbk",
        help="中文源文件编码：gbk=Windows 简体中文 ANSI 代码页 CP936（默认）；utf-8-sig=带 BOM 的 UTF-8",
    )
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写任何文件")
    parser.add_argument(
        "--strict", action="store_true", help="check 时若有未命中的词条则返回失败"
    )
    return parser


def _unused_message(ids: list[str]) -> str:
    if not ids:
        return ""
    shown = "、".join(ids[:12])
    suffix = f" 等 {len(ids)} 条" if len(ids) > 12 else ""
    return f"注意：以下映射词条没有命中当前版本的可显示字符串：{shown}{suffix}"


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    patch_root = Path(__file__).resolve().parent.parent
    target = args.project_dir.resolve()
    mapping = (args.mapping or (patch_root / "mappings" / "zh-CN.csv")).resolve()
    baseline = (args.baseline or (patch_root / "project-baseline.json")).resolve()
    tool = PatchEngine(
        target=target,
        patch_root=patch_root,
        mapping_path=mapping,
        baseline_path=baseline,
        state_dir=args.state_dir,
        source_encoding=args.source_encoding,
    )
    encoding_label = "GBK (CP936/ANSI，无 BOM)" if args.source_encoding == "gbk" else "UTF-8 with BOM"
    try:
        if args.action == "check":
            plan = tool.check()
            print(f"目标目录：{target}")
            print(f"词条 {plan.mapping_count} 条；预期替换 {plan.total_replacements} 处；涉及 {len(plan.changed_files)} 个源文件。")
            print(f"源文件输出编码：{encoding_label}（可用 --source-encoding 选择）。")
            print("仅转换输出到控制台的字符字面量；写文件、内部比较、注释和格式控制参数不会被词条匹配。")
            if plan.changed_files:
                print("受影响的源文件：" + "、".join(plan.changed_files))
            if plan.unused_ids:
                print(_unused_message(plan.unused_ids))
                if args.strict:
                    return 1
            return 0
        if args.action == "apply":
            result = tool.apply(dry_run=args.dry_run)
            if result.dry_run:
                print(f"[预览] 将把 {len(result.changed_files)} 个源文件转换为中文（{encoding_label}）：共替换 {result.total_replacements} 处，使用映射词条 {result.mapping_count} 条。")
            else:
                print(f"已应用中文补丁：{len(result.changed_files)} 个源文件，共替换 {result.total_replacements} 处；映射表 {result.mapping_count} 条；输出编码 {encoding_label}。")
                print(f"原英文已备份到补丁状态目录：{tool.state_dir}")
                print("下一步：重新生成 Release|x64；运行 python patch.py restore 可还原英文。")
            if result.unused_ids:
                print(_unused_message(result.unused_ids))
            return 0
        if args.action == "restore":
            result = tool.restore(dry_run=args.dry_run)
            if result.dry_run:
                print(f"[预览] 将把 {len(result.restored_files)} 个源文件还原为英文原文。")
            else:
                print(f"已还原英文原文：{len(result.restored_files)} 个源文件均逐字节恢复，补丁状态已清理。")
                print("下一步：重新生成 Release|x64，得到英文版程序。")
            return 0
        status = tool.status()
        print(f"目标目录：{target}")
        print(f"状态：{status.detail}")
        if status.state in ("applied", "modified", "interrupted"):
            print(f"映射表与本次应用时：{'一致' if status.mapping_matches else '不同（修改映射后需先 restore 再 apply）'}。")
            encoding_label = "GBK (CP936/ANSI，无 BOM)" if status.source_encoding == "gbk" else "UTF-8 with BOM"
            print(f"中文源文件编码：{encoding_label}。")
        return 0
    except (MappingError, PatchError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
