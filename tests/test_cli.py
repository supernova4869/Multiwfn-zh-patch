from __future__ import annotations

import csv
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout


PATCH_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATCH_ROOT))

from multiwfn_i18n import cli, engine  # noqa: E402


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name)
        self.target = self.base / "Multiwfn"
        self.target.mkdir()
        self.source = self.target / "demo.f90"
        self.source.write_text(
            'write(*,*) "Done!"\nwrite(*,*) "Input path:"\n', encoding="ascii", newline=""
        )
        self.patch_root = self.base / "patch"
        (self.patch_root / "mappings").mkdir(parents=True)
        self.mapping = self.patch_root / "mappings" / "custom.csv"
        with self.mapping.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["id", "english", "chinese", "note"])
            writer.writerow(["T001", "Done!", "完成！", ""])
            writer.writerow(["T002", "Input path:", "请输入路径：", ""])
            writer.writerow(["T003", "Never printed", "从未打印", ""])
        self.baseline = self.patch_root / "baseline.json"
        self.baseline.write_text(
            json.dumps(engine.create_baseline(self.target, ["demo.f90"])), encoding="utf-8"
        )

    def invoke(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(
                [
                    "--project-dir", str(self.target),
                    "--mapping", str(self.mapping),
                    "--baseline", str(self.baseline),
                    "--state-dir", str(self.patch_root / ".state"),
                    *arguments,
                ]
            )
        return code, out.getvalue(), err.getvalue()

    def test_check_apply_status_restore_roundtrip(self) -> None:
        before = self.source.read_bytes()
        code, out, err = self.invoke("check")
        self.assertEqual(code, 0, err)
        self.assertIn("词条 3 条", out)
        self.assertIn("预期替换 2 处", out)
        self.assertIn("T003", out)
        code, out, err = self.invoke("apply", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("预览", out)
        self.assertEqual(self.source.read_bytes(), before)
        code, out, err = self.invoke("apply")
        self.assertEqual(code, 0, err)
        self.assertIn("已应用", out)
        self.assertIn('"完成！"', self.source.read_text(encoding="gbk"))
        code, out, err = self.invoke("status")
        self.assertEqual(code, 0, err)
        self.assertIn("中文补丁已应用", out)
        code, out, err = self.invoke("restore")
        self.assertEqual(code, 0, err)
        self.assertIn("已还原英文原文", out)
        self.assertEqual(self.source.read_bytes(), before)
        code, out, err = self.invoke("status")
        self.assertEqual(code, 0, err)
        self.assertIn("英文原文", out)

    def test_cli_source_encoding_option_is_forwarded(self) -> None:
        code, out, err = self.invoke("apply", "--source-encoding", "utf-8-sig")
        self.assertEqual(code, 0, err)
        self.assertTrue(self.source.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn('"完成！"', self.source.read_text(encoding="utf-8-sig"))
        code, out, err = self.invoke("restore")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.source.read_bytes(), b'write(*,*) "Done!"\nwrite(*,*) "Input path:"\n')

    def test_linux_target_defaults_to_utf8_without_bom(self) -> None:
        self.target.joinpath("Makefile").write_text("all:\n", encoding="ascii")
        self.baseline.write_text(
            json.dumps(
                engine.create_baseline(self.target, ["Makefile", "demo.f90"], platform="linux")
            ),
            encoding="utf-8",
        )
        code, out, err = self.invoke("apply")
        self.assertEqual(code, 0, err)
        self.assertIn("UTF-8 (无 BOM)", out)
        self.assertIn("make 或 make noGUI", out)
        changed = self.source.read_bytes()
        self.assertFalse(changed.startswith(b"\xef\xbb\xbf"))
        self.assertIn('"完成！"', changed.decode("utf-8"))
        code, out, err = self.invoke("restore")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.source.read_bytes(), b'write(*,*) "Done!"\nwrite(*,*) "Input path:"\n')

    def test_explicit_platform_can_resolve_an_ambiguous_directory(self) -> None:
        self.target.joinpath("Makefile").write_text("all:\n", encoding="ascii")
        self.target.joinpath("Multiwfn.vfproj").write_text("<Project/>\n", encoding="ascii")
        self.baseline.write_text(
            json.dumps(
                engine.create_baseline(
                    self.target,
                    ["Makefile", "Multiwfn.vfproj", "demo.f90"],
                    platform="linux",
                )
            ),
            encoding="utf-8",
        )
        code, _, err = self.invoke("check")
        self.assertEqual(code, 1)
        self.assertIn("无法自动判断平台", err)
        code, out, err = self.invoke("check", "--platform", "linux")
        self.assertEqual(code, 0, err)
        self.assertIn("平台：Linux", out)

    def test_errors_are_concise_and_nonzero(self) -> None:
        code, out, err = self.invoke("restore")
        self.assertEqual(code, 1)
        self.assertIn("没有已应用", err)
        self.assertNotIn("Traceback", err)
        self.mapping.write_text("bad mapping\n", encoding="utf-8")
        code, out, err = self.invoke("apply")
        self.assertEqual(code, 1)
        self.assertIn("表头", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.source.read_text(encoding="ascii"), 'write(*,*) "Done!"\nwrite(*,*) "Input path:"\n')

    def test_strict_check_reports_unused_mapping_entries_as_failure(self) -> None:
        code, out, err = self.invoke("check", "--strict")
        self.assertEqual(code, 1)
        self.assertIn("T003", out + err)
        # A non-strict check is informational and succeeds.
        code, out, err = self.invoke("check")
        self.assertEqual(code, 0)

    def test_unknown_action_is_usage_error_not_a_patch_error(self) -> None:
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                self.invoke("explode")
        self.assertEqual(raised.exception.code, 2)

    def test_version_is_available_without_project_dir(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), "Multiwfn-zh-patch 1.5.0")

    def test_patch_py_is_the_direct_python_entrypoint_without_command_wrappers(self) -> None:
        self.assertEqual([], list(PATCH_ROOT.glob("*.cmd")))
        self.assertEqual([], list(PATCH_ROOT.glob("*.bat")))
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [
                sys.executable,
                str(PATCH_ROOT / "patch.py"),
                "--project-dir", str(self.target),
                "--mapping", str(self.mapping),
                "--baseline", str(self.baseline),
                "--state-dir", str(self.patch_root / ".state"),
                "check",
            ],
            cwd=str(PATCH_ROOT),
            env=environment,
            capture_output=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr.decode("utf-8", "replace"))
        self.assertIn("词条 3 条", completed.stdout.decode("utf-8"))
        self.assertIn("预期替换 2 处", completed.stdout.decode("utf-8"))

    def test_project_directory_is_a_required_input_parameter(self) -> None:
        for action in ("check", "status", "apply", "restore"):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as raised:
                    cli.main([action])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("--project-dir", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
