from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock


PATCH_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATCH_ROOT))

from multiwfn_i18n import engine  # noqa: E402
from multiwfn_i18n.fortran_io import scan_stdout_literals  # noqa: E402
from multiwfn_i18n.punctuation import find_non_ascii_punctuation  # noqa: E402


ENGLISH = (
    "! legacy comment: 旧注释\r\n"
    "program demo\r\n"
    'write(*,*) "Done!"\r\n'
    'write(10,*) "Done!"\r\n'
    'write(*,"(a)") \'Press ENTER button to return\'\r\n'
    'if (status == "Done!") write(*,*) "Done! "\r\n'
    "end program\r\n"
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MappingFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = pathlib.Path(self.temp.name) / "map.csv"

    def write_csv(self, rows: list[list[str]], header: list[str] | None = None) -> None:
        header = header or ["id", "english", "chinese", "note"]
        with self.path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)

    def test_csv_keeps_spaces_quotes_commas_and_bom(self) -> None:
        self.write_csv(
            [
                ["T001", " Done! ", " 完成！ ", "含逗号, 和引号"],
                ["T002", 'Input "q"', "输入“q”", ""],
            ]
        )
        entries = engine.load_mapping(self.path)
        self.assertEqual([item.id for item in entries], ["T001", "T002"])
        self.assertEqual(entries[0].english, " Done! ")
        self.assertEqual(entries[0].chinese, " 完成！ ")
        self.assertEqual(entries[1].english, 'Input "q"')

    def test_missing_or_empty_fields_and_duplicate_english_are_rejected(self) -> None:
        self.write_csv([["A", "Done!", "完成！", ""], ["B", "Done!", "好了！", ""]])
        with self.assertRaisesRegex(engine.MappingError, "重复"):
            engine.load_mapping(self.path)
        for bad_row in (["", "x", "y", ""], ["A", "x", "", ""], ["A", "", "y", ""]):
            self.write_csv([bad_row])
            with self.assertRaises(engine.MappingError):
                engine.load_mapping(self.path)

    def test_missing_header_and_non_finite_rows_are_rejected(self) -> None:
        self.write_csv([["A", "Done!", "完成！", ""]], header=["key", "en", "zh", "note"])
        with self.assertRaisesRegex(engine.MappingError, "表头"):
            engine.load_mapping(self.path)
        self.write_csv([["A", "Done!", "完成！"]])
        with self.assertRaisesRegex(engine.MappingError, "列数"):
            engine.load_mapping(self.path)
        self.write_csv([["A", "Done!", "完成！\n第二行", ""]])
        with self.assertRaisesRegex(engine.MappingError, "换行"):
            engine.load_mapping(self.path)
        # A CSV accidentally saved in Windows ANSI/UTF-16 is a configuration
        # error with a readable message, not an uncaught UnicodeDecodeError.
        self.path.write_bytes("id,english,chinese,note\nA,Done!,完成,备注\n".encode("gbk"))
        with self.assertRaisesRegex(engine.MappingError, "UTF-8"):
            engine.load_mapping(self.path)

    def test_translation_byte_budget_depends_on_selected_source_encoding(self) -> None:
        # Intel Fortran list-directed output wraps at 80 bytes.  Long
        # translations must stay within the original bytes in the encoding
        # actually written; short labels may grow up to 40 bytes.
        self.write_csv([["LONG", "This is an original prompt of forty-six ASCII bytes.", "这" * 30, ""]])
        with self.assertRaisesRegex(engine.MappingError, "GBK 字节"):
            engine.load_mapping(self.path)  # default output encoding is GBK
        self.write_csv([["SHORT", "Done!", "完成！", ""]])
        self.assertEqual(engine.load_mapping(self.path)[0].chinese, "完成！")
        # 30 GBK bytes fit the original 30 ASCII bytes (and the 40-byte short
        # ceiling), while the same text is 45 UTF-8 bytes and must be rejected
        # when UTF-8 is explicitly selected.
        self.write_csv([["BORDER", "A" * 30, "中" * 15, ""]])
        self.assertEqual(engine.load_mapping(self.path, "gbk")[0].chinese, "中" * 15)
        with self.assertRaisesRegex(engine.MappingError, "UTF-8 字节"):
            engine.load_mapping(self.path, "utf-8-sig")
        self.assertEqual(
            engine.load_mapping(self.path, "utf-8", enforce_byte_budget=False)[0].chinese,
            "中" * 15,
        )


class PureTranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.entries = [
            engine.MappingEntry("T001", "Done!", "完成！", ""),
            engine.MappingEntry("T002", "Press ENTER button to return", "按 ENTER 键返回", ""),
            engine.MappingEntry("T004", "Done! ", "成功了！", ""),
            engine.MappingEntry("T005", "no", "否", ""),
        ]

    def test_only_stdout_literals_are_localized(self) -> None:
        result = engine.localize_text(ENGLISH, self.entries)
        self.assertEqual(result.replacements, 3)
        self.assertEqual(result.changed_ids, {"T001", "T002", "T004"})
        self.assertIn('write(*,*) "完成！"', result.text)
        self.assertIn("'按 ENTER 键返回'", result.text)
        self.assertIn('write(10,*) "Done!"', result.text)
        self.assertIn('if (status == "Done!")', result.text)
        self.assertIn('write(*,*) "成功了！"', result.text)
        # Explicit-format descriptor is ordinary text unless the user maps it.
        self.assertIn('"(a)"', result.text)
        self.assertEqual(result.text.count("\r\n"), ENGLISH.count("\r\n"))

    def test_mapping_format_literal_translates_it_whole(self) -> None:
        # A valid translated format deliberately remains a valid format.
        entries = [engine.MappingEntry("F001", "(a)", "(a)", "")]
        result = engine.localize_text('write(*,"(a)") "x"\n', entries)
        self.assertEqual(result.replacements, 0)  # same text is rejected
        entries = [engine.MappingEntry("F001", "(a)", "(a,1x)", "")]
        result = engine.localize_text('write(*,"(a)") "x"\n', entries)
        self.assertEqual(result.text, 'write(*,"(a,1x)") "x"\n')
        self.assertEqual(result.changed_ids, {"F001"})

    def test_translation_can_be_decoded_again_and_uses_safe_quote_escaping(self) -> None:
        entries = [engine.MappingEntry("Q", 'Input "q"', '输入 "返回" 或“q”', "")]
        result = engine.localize_text('write(*,*) "Input ""q"""\n', entries)
        self.assertEqual([x.value for x in scan_stdout_literals(result.text)], ['输入 "返回" 或“q”'])
        entries = [engine.MappingEntry("Q", "Done!", "它's 完成!", "")]
        result = engine.localize_text("write(*,*) 'Done!'\n", entries)
        self.assertIn("'它''s 完成!'", result.text)

    def test_no_maps_leaves_every_character_identical(self) -> None:
        result = engine.localize_text(ENGLISH, self.entries[:2])
        self.assertEqual(result.replacements, 2)  # direct Done! and the long ENTER prompt
        only_no = engine.localize_text(ENGLISH, [])
        self.assertEqual(only_no.text, ENGLISH)
        self.assertEqual(only_no.replacements, 0)


class EngineEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name)
        self.patch_root = self.base / "Multiwfn-zh-patch"
        self.target = self.base / "Multiwfn"
        self.target.mkdir()
        self.state = self.patch_root / ".state"
        self.mapping_path = self.patch_root / "mappings" / "test.csv"
        self.mapping_path.parent.mkdir(parents=True)
        with self.mapping_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["id", "english", "chinese", "note"])
            writer.writerow(["T001", "Done!", "完成！", ""])
            writer.writerow(["T002", "Press ENTER button to return", "按 ENTER 键返回", ""])
            writer.writerow(["T003", "Done! ", "成功了！", ""])
            writer.writerow(["UNUSED", "This is not in the target", "未使用", ""])

        self.main = self.target / "demo.f90"
        self.main.write_bytes(ENGLISH.encode("gb18030"))
        self.untouched = self.target / "other.f90"
        self.untouched.write_bytes(b'write(10,*) "Done!"\n')
        self.baseline_path = self.patch_root / "baseline.json"
        baseline = engine.create_baseline(self.target, ["demo.f90", "other.f90"])
        self.baseline_path.write_text(json.dumps(baseline), encoding="utf-8")

    def make_engine(self, source_encoding: str = "gbk") -> engine.PatchEngine:
        return engine.PatchEngine(
            target=self.target,
            patch_root=self.patch_root,
            mapping_path=self.mapping_path,
            baseline_path=self.baseline_path,
            source_encoding=source_encoding,
        )

    def test_apply_changes_only_localized_files_and_restore_is_byte_exact(self) -> None:
        original_main = self.main.read_bytes()
        original_other = self.untouched.read_bytes()
        tool = self.make_engine()
        plan = tool.check()
        self.assertEqual(plan.total_replacements, 3)
        self.assertEqual(plan.changed_files, ["demo.f90"])
        self.assertEqual(plan.unused_ids, ["UNUSED"])
        result = tool.apply()
        self.assertEqual(result.total_replacements, 3)
        self.assertEqual(result.changed_files, ["demo.f90"])
        self.assertEqual(result.unused_ids, ["UNUSED"])
        changed = self.main.read_bytes()
        self.assertFalse(changed.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(self.untouched.read_bytes(), original_other)
        decoded = changed.decode("gbk")
        self.assertIn('write(*,*) "完成！"', decoded)
        self.assertIn('write(10,*) "Done!"', decoded)
        self.assertIn('if (status == "Done!") write(*,*) "成功了！"', decoded)
        self.assertEqual((self.state / "backup" / "demo.f90").read_bytes(), original_main)
        manifest = json.loads((self.state / "applied.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["source_encoding"], "gbk")
        self.assertEqual(manifest["files"]["demo.f90"]["before_sha256"], sha(original_main))
        self.assertEqual(manifest["files"]["demo.f90"]["after_sha256"], sha(changed))
        self.assertEqual(manifest["total_replacements"], 3)
        self.assertEqual(tool.status().state, "applied")
        restored = tool.restore()
        self.assertEqual(restored.restored_files, ["demo.f90"])
        self.assertEqual(self.main.read_bytes(), original_main)
        self.assertEqual(self.untouched.read_bytes(), original_other)
        self.assertFalse(self.state.exists())
        self.assertEqual(tool.status().state, "english")

    def test_dry_run_and_check_never_modify_target_or_state(self) -> None:
        before = self.main.read_bytes()
        tool = self.make_engine()
        result = tool.apply(dry_run=True)
        self.assertTrue(result.dry_run)
        self.assertEqual(result.total_replacements, 3)
        self.assertEqual(self.main.read_bytes(), before)
        self.assertFalse(self.state.exists())
        self.assertEqual(tool.status().state, "english")

    def test_apply_refuses_non_baseline_target_and_second_apply(self) -> None:
        self.main.write_bytes(self.main.read_bytes() + b"! user change\n")
        tool = self.make_engine()
        with self.assertRaisesRegex(engine.PatchError, "基准"):
            tool.apply()
        self.assertFalse(self.state.exists())
        self.main.write_bytes(ENGLISH.encode("gb18030"))
        tool.apply()
        localized = self.main.read_bytes()
        with self.assertRaisesRegex(engine.PatchError, "已经应用"):
            tool.apply()
        self.assertEqual(self.main.read_bytes(), localized)

    def test_restore_refuses_local_edits_and_they_are_not_discarded(self) -> None:
        tool = self.make_engine()
        tool.apply()
        localized = self.main.read_bytes()
        edited = localized + b"! translated-era edit\r\n"
        self.main.write_bytes(edited)
        with self.assertRaisesRegex(engine.PatchError, "当前内容"):
            tool.restore()
        self.assertEqual(self.main.read_bytes(), edited)
        self.assertTrue((self.state / "applied.json").exists())
        self.assertEqual(tool.status().state, "modified")

    def test_custom_external_mapping_is_actually_used(self) -> None:
        with self.mapping_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["id", "english", "chinese", "note"])
            writer.writerow(["CUSTOM", "Done!", "外部词条自定义译文", ""])
        tool = self.make_engine()
        result = tool.apply()
        self.assertEqual(result.total_replacements, 1)
        decoded = self.main.read_bytes().decode("gbk")
        self.assertIn("外部词条自定义译文", decoded)
        self.assertNotIn("完成！", decoded)

    def test_source_encoding_can_be_selected_explicitly(self) -> None:
        tool = self.make_engine("utf-8-sig")
        tool.apply()
        changed = self.main.read_bytes()
        self.assertTrue(changed.startswith(b"\xef\xbb\xbf"))
        self.assertIn('write(*,*) "完成！"', changed[3:].decode("utf-8"))
        manifest = json.loads((self.state / "applied.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["source_encoding"], "utf-8-sig")
        tool.restore()
        self.assertEqual(self.main.read_bytes(), ENGLISH.encode("gb18030"))

    def test_linux_utf8_source_encoding_keeps_lf_and_has_no_bom(self) -> None:
        self.main.write_bytes(b'write(*,*) "Done!"\nwrite(*,*) "Input path:"\n')
        baseline = engine.create_baseline(
            self.target, ["demo.f90", "other.f90"], platform="linux"
        )
        self.baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
        tool = engine.PatchEngine(
            target=self.target,
            patch_root=self.patch_root,
            mapping_path=self.mapping_path,
            baseline_path=self.baseline_path,
            source_encoding="utf-8",
            platform="linux",
        )
        tool.apply()
        changed = self.main.read_bytes()
        self.assertFalse(changed.startswith(b"\xef\xbb\xbf"))
        self.assertIn('write(*,*) "完成！"', changed.decode("utf-8"))
        self.assertNotIn(b"\r\n", changed)
        manifest = json.loads((self.state / "applied.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["platform"], "linux")
        self.assertEqual(manifest["source_encoding"], "utf-8")

    def test_unencodable_translation_is_rejected_before_writing(self) -> None:
        with self.mapping_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["id", "english", "chinese", "note"])
            writer.writerow(["EMOJI", "Done!", "完成😀", "not encodable as GBK"])
        original = self.main.read_bytes()
        tool = self.make_engine()
        with self.assertRaisesRegex(engine.MappingError, "GBK"):
            tool.apply()
        self.assertEqual(self.main.read_bytes(), original)
        self.assertFalse(self.state.exists())

    def test_write_failure_rolls_back_already_written_files(self) -> None:
        before = self.main.read_bytes()
        # Make other.f90 localizable so there are two writes to roll back.
        self.other = self.untouched
        self.other.write_bytes('write(*,*) "Done!"\n'.encode("ascii"))
        baseline = engine.create_baseline(self.target, ["demo.f90", "other.f90"])
        self.baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
        tool = self.make_engine()
        real_atomic = engine._atomic_write
        calls = {"n": 0}

        def flaky(path: pathlib.Path, data: bytes) -> None:
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated disk failure")
            real_atomic(path, data)

        with mock.patch.object(engine, "_atomic_write", side_effect=flaky):
            with self.assertRaises(OSError):
                tool.apply()
        self.assertEqual(self.main.read_bytes(), before)
        self.assertEqual(self.other.read_bytes(), b'write(*,*) "Done!"\n')
        self.assertFalse(self.state.exists())

    def test_restore_can_resume_after_partial_restore(self) -> None:
        other = self.untouched
        other.write_bytes(b'write(*,*) "Done!"\n')
        baseline = engine.create_baseline(self.target, ["demo.f90", "other.f90"])
        self.baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
        tool = self.make_engine()
        tool.apply()
        # Simulate a previous restore that already put demo.f90 back.
        self.main.write_bytes(ENGLISH.encode("gb18030"))
        restored = tool.restore()
        self.assertEqual(set(restored.restored_files), {"demo.f90", "other.f90"})
        self.assertEqual(other.read_bytes(), b'write(*,*) "Done!"\n')
        self.assertEqual(self.main.read_bytes(), ENGLISH.encode("gb18030"))

    def test_status_detects_changed_mapping_but_applied_source_matches(self) -> None:
        tool = self.make_engine()
        tool.apply()
        self.assertTrue(tool.status().mapping_matches)
        self.mapping_path.write_text(
            self.mapping_path.read_text(encoding="utf-8-sig") + 'X,Done!,好的!,\n',
            encoding="utf-8-sig",
        )
        status = tool.status()
        self.assertEqual(status.state, "applied")
        self.assertFalse(status.mapping_matches)


class ShippedEncodingTests(unittest.TestCase):
    def test_every_shipped_translation_is_encodable_in_the_default_ansi_code_page(self) -> None:
        entries = engine.load_mapping(PATCH_ROOT / "mappings" / "zh-CN.csv")
        for entry in entries:
            with self.subTest(entry=entry.id):
                encoded = entry.chinese.encode("gbk")
                self.assertEqual(encoded.decode("gbk"), entry.chinese)
                if entry.chinese.isascii():
                    self.assertEqual(encoded, entry.chinese.encode("ascii"))

    def test_shipped_translations_use_only_ascii_punctuation(self) -> None:
        entries = engine.load_mapping(PATCH_ROOT / "mappings" / "zh-CN.csv")
        for entry in entries:
            with self.subTest(entry=entry.id):
                self.assertEqual([], find_non_ascii_punctuation(entry.chinese))


if __name__ == "__main__":
    unittest.main()
