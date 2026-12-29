"""Mapping validation and reversible, hash-checked source localization."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .fortran_io import decode_source, encode_literal, scan_stdout_literals


SOURCE_ENCODINGS = ("gbk", "utf-8-sig")


class MappingError(ValueError):
    """The external terminology file is invalid."""


class PatchError(RuntimeError):
    """An operation cannot safely proceed."""


@dataclass(frozen=True)
class MappingEntry:
    id: str
    english: str
    chinese: str
    note: str = ""


@dataclass
class LocalizationResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def replacements(self) -> int:
        return sum(self.counts.values())

    @property
    def changed_ids(self) -> set[str]:
        return set(self.counts)


@dataclass
class Plan:
    mapping_count: int
    total_replacements: int
    changed_files: list[str]
    unused_ids: list[str]
    replacements_by_id: dict[str, int]


@dataclass
class ApplyResult:
    mapping_count: int
    total_replacements: int
    changed_files: list[str]
    unused_ids: list[str]
    replacements_by_id: dict[str, int]
    dry_run: bool = False


@dataclass
class RestoreResult:
    restored_files: list[str]
    dry_run: bool = False


@dataclass
class Status:
    state: str
    applied_files: int = 0
    localized_files: int = 0
    original_files: int = 0
    modified_files: list[str] = field(default_factory=list)
    mapping_matches: bool = True
    source_encoding: str = ""
    detail: str = ""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_mapping(path: Path, source_encoding: str = "gbk") -> list[MappingEntry]:
    """Load a UTF-8 CSV mapping with columns id,english,chinese,note.

    The display-literal byte budget is checked in the encoding that will be
    written to the Fortran sources (GBK by default, or BOM UTF-8).
    """

    expected = ["id", "english", "chinese", "note"]
    if source_encoding not in SOURCE_ENCODINGS:
        raise MappingError(
            f"不支持的源文件编码 {source_encoding!r}；可选：{', '.join(SOURCE_ENCODINGS)}"
        )
    budget_encoding = "utf-8" if source_encoding == "utf-8-sig" else "gbk"
    encoding_label = "UTF-8" if budget_encoding == "utf-8" else "GBK"
    # Intel Fortran's list-directed console output wraps at 80 bytes.  Its
    # wrapper works on bytes, so a longer UTF-8 translation can put a line
    # break inside a Chinese code point.  Short labels are allowed to grow to
    # this small ceiling; longer literals may not grow at all in UTF-8 bytes.
    short_literal_byte_ceiling = 40
    entries: list[MappingEntry] = []
    ids: set[str] = set()
    english_values: dict[str, str] = {}
    try:
        raw_text = path.read_bytes()
    except OSError as exc:
        raise MappingError(f"无法读取词条映射表：{path}：{exc}") from exc
    try:
        decoded_text = raw_text.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MappingError(
            f"词条映射表不是 UTF-8 编码：{path}。请用支持 UTF-8 的编辑器另存为 UTF-8 CSV。"
        ) from exc
    with io.StringIO(decoded_text, newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or [name.strip() for name in reader.fieldnames] != expected:
            raise MappingError(
                f"词条映射表表头必须为 {','.join(expected)}，实际为 {reader.fieldnames!r}"
            )
        # If a header had surrounding spaces, DictReader's keys still contain
        # them.  Normalize keys once so data rows are handled consistently.
        reader.fieldnames = [name.strip() for name in reader.fieldnames]
        for line_number, row in enumerate(reader, start=2):
            if None in row or any(row.get(name) is None for name in expected):
                raise MappingError(f"词条映射表第 {line_number} 行：列数不是 4 列")
            values = {name: row.get(name, "") for name in expected}
            if any("\r" in value or "\n" in value for value in values.values()):
                raise MappingError(f"词条映射表第 {line_number} 行：字段中不允许换行")
            entry_id = values["id"].strip()
            english = values["english"]
            chinese = values["chinese"]
            note = values["note"].strip()
            if not entry_id:
                raise MappingError(f"词条映射表第 {line_number} 行：id 不能为空")
            if not english.strip():
                raise MappingError(f"词条映射表第 {line_number} 行：english 不能为空")
            if not chinese.strip():
                raise MappingError(f"词条映射表第 {line_number} 行：chinese 不能为空")
            try:
                original_bytes = len(english.encode(budget_encoding))
                translated_bytes = len(chinese.encode(budget_encoding))
            except UnicodeEncodeError as exc:
                raise MappingError(
                    f"词条映射表第 {line_number} 行：english 或 chinese 无法用 {encoding_label} 编码。"
                    "请修改词条，或对该供 UTF-8 环境使用的映射表显式选择 --source-encoding utf-8-sig。"
                ) from exc
            byte_budget = max(original_bytes, short_literal_byte_ceiling)
            if translated_bytes > byte_budget:
                raise MappingError(
                    f"词条映射表第 {line_number} 行：chinese 的 {encoding_label} 字节数 {translated_bytes} "
                    f"超过安全预算 {byte_budget}（英文 {original_bytes} 字节）。"
                    "较长的中文译文请使用半角标点并压缩措辞，避免 Intel Fortran 的 80 字节自动换行截断多字节汉字。"
                )
            if entry_id in ids:
                raise MappingError(f"词条映射表第 {line_number} 行：重复的 id {entry_id!r}")
            if english in english_values:
                raise MappingError(
                    f"词条映射表第 {line_number} 行：english 原文重复（与 {english_values[english]}）"
                )
            ids.add(entry_id)
            english_values[english] = entry_id
            entries.append(MappingEntry(entry_id, english, chinese, note))
    if not entries:
        raise MappingError("词条映射表中没有词条")
    return entries


def localize_text(source: str, entries: list[MappingEntry] | dict[str, MappingEntry]) -> LocalizationResult:
    """Localize only stdout display literals matched by an exact decoded value."""

    mapping = entries if isinstance(entries, dict) else {item.english: item for item in entries}
    counts: Counter[str] = Counter()
    result = source
    # Replace from the end so earlier source offsets remain valid.
    for literal in reversed(scan_stdout_literals(source)):
        entry = mapping.get(literal.value)
        if entry is None or entry.chinese == literal.value:
            continue
        replacement = encode_literal(literal.quote, entry.chinese)
        result = result[:literal.start] + replacement + result[literal.end:]
        counts[entry.id] += 1
    return LocalizationResult(result, dict(sorted(counts.items())))


def _safe_relative(relative: str) -> Path:
    if "\\" in relative or relative.startswith("/"):
        raise ValueError(f"invalid baseline path: {relative!r}")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts or not pure.parts:
        raise ValueError(f"invalid baseline path: {relative!r}")
    return Path(*pure.parts)


def create_baseline(target: Path, relative_paths: list[str]) -> dict:
    files: dict[str, dict] = {}
    for relative in sorted(relative_paths):
        path = target.joinpath(*PurePosixPath(relative).parts)
        raw = path.read_bytes()
        files[relative] = {"sha256": sha256_bytes(raw), "size": len(raw)}
    return {
        "schema": 1,
        "description": "Original English source files for Multiwfn 2026.12.26 Win64",
        "files": files,
    }


def load_baseline(path: Path) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PatchError(f"无法加载原始文件基准：{path}：{exc}") from exc
    if data.get("schema") != 1 or not isinstance(data.get("files"), dict) or not data["files"]:
        raise PatchError(f"原始文件基准格式无效：{path}")
    for relative, record in data["files"].items():
        _safe_relative(relative)
        if not isinstance(record, dict) or not isinstance(record.get("sha256"), str):
            raise PatchError(f"原始文件基准条目无效：{relative}")
    return data["files"]


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".zhpatch-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class PatchEngine:
    """Apply/restore a localization against one fixed source baseline.

    State and original-byte backups live under patch_root/.state, outside the
    Multiwfn target directory.  Restore checks current hashes first and will
    never silently discard edits made after localization.
    """

    def __init__(
        self,
        target: Path,
        patch_root: Path,
        mapping_path: Path,
        baseline_path: Path,
        state_dir: Path | None = None,
        source_encoding: str = "gbk",
    ) -> None:
        self.target = Path(target).resolve()
        self.patch_root = Path(patch_root).resolve()
        self.mapping_path = Path(mapping_path).resolve()
        self.baseline_path = Path(baseline_path).resolve()
        if source_encoding not in SOURCE_ENCODINGS:
            raise PatchError(
                f"不支持的源文件编码 {source_encoding!r}；可选：{', '.join(SOURCE_ENCODINGS)}"
            )
        self.source_encoding = source_encoding
        self.state_dir = (
            Path(state_dir).resolve() if state_dir is not None else self.patch_root / ".state"
        )
        self.backup_dir = self.state_dir / "backup"
        self.manifest_path = self.state_dir / "applied.json"

    def _baseline(self) -> dict[str, dict]:
        return load_baseline(self.baseline_path)

    def _verify_baseline(self, baseline: dict[str, dict]) -> list[str]:
        mismatches: list[str] = []
        for relative, record in baseline.items():
            path = self.target.joinpath(*PurePosixPath(relative).parts)
            if not path.is_file():
                mismatches.append(f"{relative}（缺失）")
                continue
            raw = path.read_bytes()
            if len(raw) != record.get("size", len(raw)) or sha256_bytes(raw) != record["sha256"]:
                mismatches.append(relative)
        return mismatches

    def _scan_target(
        self, baseline: dict[str, dict], entries: list[MappingEntry]
    ) -> tuple[dict[str, LocalizationResult], dict[str, bytes], list[str], list[str], dict[str, int]]:
        mapping = {entry.english: entry for entry in entries}
        per_file: dict[str, LocalizationResult] = {}
        original: dict[str, bytes] = {}
        counts: Counter[str] = Counter()
        for relative in sorted(baseline):
            if not relative.lower().endswith(".f90"):
                continue
            path = self.target.joinpath(*PurePosixPath(relative).parts)
            raw = path.read_bytes()
            original[relative] = raw
            try:
                text, _ = decode_source(raw)
            except UnicodeError as exc:
                raise PatchError(f"无法解码源文件 {relative}：{exc}") from exc
            localized = localize_text(text, mapping)
            if localized.replacements:
                per_file[relative] = localized
                counts.update(localized.counts)
        unused = [entry.id for entry in entries if entry.id not in counts]
        return per_file, original, list(per_file), unused, dict(sorted(counts.items()))

    def check(self) -> Plan:
        baseline = self._baseline()
        mismatches = self._verify_baseline(baseline)
        if mismatches:
            raise PatchError(self._mismatch_message(mismatches))
        entries = load_mapping(self.mapping_path, self.source_encoding)
        per_file, _, changed_files, unused, counts = self._scan_target(baseline, entries)
        return Plan(
            mapping_count=len(entries),
            total_replacements=sum(item.replacements for item in per_file.values()),
            changed_files=changed_files,
            unused_ids=unused,
            replacements_by_id=counts,
        )

    @staticmethod
    def _mismatch_message(mismatches: list[str]) -> str:
        sample = "、".join(mismatches[:5])
        more = f" 等 {len(mismatches)} 项" if len(mismatches) > 5 else ""
        return (
            "目标文件与原始英文基准不一致，未做任何修改："
            f"{sample}{more}。请先用 restore 还原，或确认 --target 指向正确的 Multiwfn 目录。"
        )

    def apply(self, dry_run: bool = False) -> ApplyResult:
        if self.state_dir.exists():
            raise PatchError("中文补丁已经应用（或还原未完成）。请先运行 restore，不能重复应用。")
        baseline = self._baseline()
        mismatches = self._verify_baseline(baseline)
        if mismatches:
            raise PatchError(self._mismatch_message(mismatches))
        entries = load_mapping(self.mapping_path, self.source_encoding)
        per_file, original, changed_files, unused, counts = self._scan_target(baseline, entries)
        total = sum(item.replacements for item in per_file.values())
        if not changed_files or not total:
            raise PatchError("映射表没有命中任何可替换的屏幕提示，未做修改。请检查 english 列与目标版本。")
        if dry_run:
            return ApplyResult(
                len(entries), total, changed_files, unused, counts, dry_run=True
            )

        localized_bytes: dict[str, bytes] = {}
        file_records: dict[str, dict] = {}
        for relative, localized in per_file.items():
            # The default is GBK (Windows ANSI CP936): it is understood by both
            # the Visual Studio editor and Intel Fortran on a Simplified
            # Chinese system, and the exe emits bytes that match the default
            # console code page.  UTF-8 with BOM remains selectable for UTF-8
            # consoles/compiler setups.  Restore always uses exact original
            # bytes, never a reverse transcoding.
            try:
                new_raw = localized.text.encode(self.source_encoding)
            except UnicodeEncodeError as exc:
                offending = localized.text[exc.start:exc.end]
                raise PatchError(
                    f"词条译文包含无法用 {self.source_encoding.upper()} 编码的字符 {offending!r}；"
                    "请修改映射表，或显式使用 --source-encoding utf-8-sig。未写入任何文件。"
                ) from exc
            localized_bytes[relative] = new_raw
            old_raw = original[relative]
            file_records[relative] = {
                "before_sha256": sha256_bytes(old_raw),
                "before_size": len(old_raw),
                "after_sha256": sha256_bytes(new_raw),
                "after_size": len(new_raw),
                "replacements": localized.replacements,
            }

        self.state_dir.parent.mkdir(parents=True, exist_ok=True)
        temporary_state = Path(
            tempfile.mkdtemp(prefix=".state-tmp-", dir=self.state_dir.parent)
        )
        manifest = {
            "schema": 1,
            "language": "zh-CN",
            "source_encoding": self.source_encoding,
            "applied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mapping": {
                "file": self.mapping_path.name,
                "sha256": sha256_file(self.mapping_path),
                "entries": len(entries),
            },
            "total_replacements": total,
            "files": file_records,
        }
        try:
            backup = temporary_state / "backup"
            backup.mkdir()
            for relative in changed_files:
                relative_path = _safe_relative(relative)
                destination = backup.joinpath(*relative_path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(original[relative])
            (temporary_state / "applied.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            os.replace(temporary_state, self.state_dir)
        except BaseException:
            shutil.rmtree(temporary_state, ignore_errors=True)
            raise

        written: list[str] = []
        try:
            for relative in changed_files:
                _atomic_write(
                    self.target.joinpath(*_safe_relative(relative).parts),
                    localized_bytes[relative],
                )
                written.append(relative)
        except BaseException as exc:
            rollback_errors: list[str] = []
            for relative in written:
                try:
                    _atomic_write(
                        self.target.joinpath(*_safe_relative(relative).parts),
                        original[relative],
                    )
                except BaseException as rollback_exc:  # pragma: no cover - defensive
                    rollback_errors.append(f"{relative}: {rollback_exc}")
            if rollback_errors:
                raise PatchError(
                    "写入中文源文件失败，且回滚未完全成功；已保留 .state，请修复后运行 restore。"
                    + "；".join(rollback_errors)
                ) from exc
            shutil.rmtree(self.state_dir, ignore_errors=True)
            raise
        return ApplyResult(len(entries), total, changed_files, unused, counts, dry_run=False)

    def _load_manifest(self) -> dict:
        if not self.manifest_path.is_file():
            raise PatchError("没有找到可还原的中文补丁状态，目标应为英文原文。")
        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PatchError(f"补丁状态文件损坏：{exc}") from exc
        if (
            manifest.get("schema") != 1
            or not isinstance(manifest.get("files"), dict)
            or not manifest["files"]
        ):
            raise PatchError("补丁状态文件格式无效。")
        return manifest

    def restore(self, dry_run: bool = False) -> RestoreResult:
        if not self.state_dir.exists():
            raise PatchError("当前没有已应用的中文补丁，无需还原。")
        manifest = self._load_manifest()
        records = manifest["files"]
        backups: dict[str, bytes] = {}
        current_kinds: dict[str, str] = {}
        conflicts: list[str] = []
        for relative, record in records.items():
            rel_path = _safe_relative(relative)
            backup_path = self.backup_dir.joinpath(*rel_path.parts)
            if not backup_path.is_file():
                raise PatchError(f"补丁状态缺少原始文件备份：{relative}")
            backup = backup_path.read_bytes()
            if sha256_bytes(backup) != record.get("before_sha256"):
                raise PatchError(f"原始文件备份校验失败：{relative}")
            backups[relative] = backup
            target_path = self.target.joinpath(*rel_path.parts)
            if not target_path.is_file():
                conflicts.append(f"{relative}（缺失）")
                continue
            digest = sha256_bytes(target_path.read_bytes())
            if digest == record.get("after_sha256"):
                current_kinds[relative] = "localized"
            elif digest == record.get("before_sha256"):
                current_kinds[relative] = "original"
            else:
                conflicts.append(relative)
        if conflicts:
            sample = "、".join(conflicts[:5])
            raise PatchError(
                f"还原已取消：以下文件在应用补丁后又被修改，当前内容与中文版或英文原文均不一致：{sample}。"
                "为避免覆盖你的修改，未写入任何文件。请先备份或手工恢复这些文件。"
            )
        files = list(records)
        if dry_run:
            return RestoreResult(files, dry_run=True)
        restored: list[str] = []
        for relative in files:
            _atomic_write(
                self.target.joinpath(*_safe_relative(relative).parts), backups[relative]
            )
            restored.append(relative)
        # Verify every restored file before deleting the only backup/state.
        problems = [
            relative
            for relative in files
            if sha256_bytes(self.target.joinpath(*_safe_relative(relative).parts).read_bytes())
            != records[relative]["before_sha256"]
        ]
        if problems:  # pragma: no cover - defensive
            raise PatchError("还原后的文件校验失败，已保留 .state 以便再次还原：" + "、".join(problems))
        shutil.rmtree(self.state_dir)
        return RestoreResult(restored, dry_run=False)

    def status(self) -> Status:
        if not self.state_dir.exists():
            return Status(state="english", detail="英文原文；中文补丁尚未应用。")
        manifest = self._load_manifest()
        records = manifest["files"]
        localized = 0
        original = 0
        modified: list[str] = []
        for relative, record in records.items():
            path = self.target.joinpath(*_safe_relative(relative).parts)
            if not path.is_file():
                modified.append(relative)
                continue
            digest = sha256_file(path)
            if digest == record.get("after_sha256"):
                localized += 1
            elif digest == record.get("before_sha256"):
                original += 1
            else:
                modified.append(relative)
        if modified:
            state = "modified"
            detail = f"中文补丁状态存在，但有 {len(modified)} 个文件被改动或缺失。"
        elif original == len(records):
            state = "interrupted"
            detail = "检测到未完成的还原：所有受管文件已回到英文，但状态目录仍在；可再次运行 restore 清理。"
        else:
            state = "applied"
            detail = f"中文补丁已应用：{localized}/{len(records)} 个受管文件为中文版。"
        mapping_matches = False
        try:
            mapping_matches = (
                self.mapping_path.is_file()
                and sha256_file(self.mapping_path) == manifest.get("mapping", {}).get("sha256")
            )
        except OSError:
            mapping_matches = False
        return Status(
            state=state,
            applied_files=len(records),
            localized_files=localized,
            original_files=original,
            modified_files=modified,
            mapping_matches=mapping_matches,
            source_encoding=manifest.get("source_encoding", "utf-8-sig"),
            detail=detail,
        )
