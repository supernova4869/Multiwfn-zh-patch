from __future__ import annotations

import pathlib
import sys
import unittest


PATCH_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATCH_ROOT))

from multiwfn_i18n.fortran_io import (  # noqa: E402
    decode_source,
    encode_literal,
    scan_stdout_literals,
)


class StdoutLiteralTests(unittest.TestCase):
    def values(self, source: str) -> list[str]:
        return [literal.value for literal in scan_stdout_literals(source)]

    def test_simple_list_directed_write_is_found(self) -> None:
        source = 'program p\nwrite(*,*) "Press ENTER button to return"\nend program\n'
        self.assertEqual(self.values(source), ["Press ENTER button to return"])

    def test_implied_do_commas_and_nested_parentheses_are_not_confused(self) -> None:
        source = 'write(*,*) "Values:", (i, i=1,3), "Done!"\n'
        self.assertEqual(self.values(source), ["Values:", "Done!"])

    def test_file_writes_are_not_treated_as_screen_output(self) -> None:
        source = (
            'write(10,*) "Leave this file byte alone"\n'
            'write(outunit,"(a)") "Done!"\n'
            'write(0,*) "stderr is not stdout"\n'
            'write(*,*) "Screen text"\n'
        )
        self.assertEqual(self.values(source), ["Screen text"])

    def test_stdout_unit_forms_are_supported(self) -> None:
        source = (
            'write(6,*) "six"\n'
            'write(unit=6,fmt=*) "unit six"\n'
            'write(unit=*, fmt="(a)") "star unit"\n'
            'print *, "print star"\n'
            'print "(a)", "print format"\n'
        )
        self.assertEqual(
            self.values(source),
            ["six", "unit six", "(a)", "star unit", "print star", "(a)", "print format"],
        )

    def test_control_list_strings_other_than_format_are_not_output(self) -> None:
        source = (
            'write(*,"(a)",advance="no") "Prompt: "\n'
            'write(*,advance="no",fmt="(a)") "Second"\n'
            'write(*,advance="no") "Not a format"\n'
        )
        self.assertEqual(
            self.values(source), ["(a)", "Prompt: ", "(a)", "Second", "Not a format"]
        )
        self.assertNotIn("no", self.values(source))

    def test_continuation_between_tokens_and_inside_string(self) -> None:
        source = (
            'write(*,*) "First ", &  ! outside a character context\n'
            '  & "second"\n'
            'write(*,*) "Joined&\n'
            '& together"\n'
        )
        self.assertEqual(self.values(source), ["First ", "second", "Joined together"])

    def test_crlf_and_cr_only_line_endings_are_preserved_by_offsets(self) -> None:
        source = 'write(*,*) "One"\r\nwrite(*,*) "Two"\rwrite(*,*) "Three"\n'
        literals = scan_stdout_literals(source)
        self.assertEqual([item.value for item in literals], ["One", "Two", "Three"])
        for item in literals:
            self.assertEqual(source[item.start:item.end], f'"{item.value}"')

    def test_doubled_quotes_single_quotes_and_comments(self) -> None:
        source = (
            '! write(*,*) "Not code"\n'
            "write(*,*) 'It''s fine' ! write(*,*) \"Not output\"\n"
            'write(*,*) "Input ""q"" can return"\n'
            's = "write(*,*) ""not a statement"""\n'
        )
        self.assertEqual(self.values(source), ["It's fine", 'Input "q" can return'])

    def test_inline_if_and_semicolon_statements(self) -> None:
        source = (
            'if (mode=="quiet") write(*,*) "Loud message"\n'
            'x=1; write(*,*) "After semicolon"; y=2\n'
            'read(*,*) reply ! "not an output literal"\n'
        )
        self.assertEqual(self.values(source), ["Loud message", "After semicolon"])

    def test_menutitle_helper_literal_arguments_are_display_text(self) -> None:
        source = (
            'call menutitle("Other functions (Part 3)",10,2)\n'
            'call Menutitle( "Lead text " // trim(label), 10, 1)\n'
            'call other_helper("not displayed by menutitle")\n'
        )
        self.assertEqual(self.values(source), ["Other functions (Part 3)", "Lead text "])

    def test_continuations_inside_format_string(self) -> None:
        source = (
            "write(*,'(a,&\n"
            "&a)') 'Hello'\n"
        )
        # The first literal is the format, the second is the actual output item.
        self.assertEqual(self.values(source), ["(a,a)", "Hello"])

    def test_same_line_occurrences_are_separate(self) -> None:
        source = 'write(*,*) "x", "x", "Done!"\n'
        literals = scan_stdout_literals(source)
        self.assertEqual([item.value for item in literals], ["x", "x", "Done!"])
        self.assertEqual(len({(item.start, item.end) for item in literals}), 3)

    def test_encode_literal_uses_original_quote_and_doubles_escapes(self) -> None:
        self.assertEqual(encode_literal('"', '输入 "q" 返回'), '"输入 ""q"" 返回"')
        self.assertEqual(encode_literal("'", "It's 中文"), "'It''s 中文'")


class SourceEncodingTests(unittest.TestCase):
    def test_utf8_and_bom_decode(self) -> None:
        self.assertEqual(decode_source("write(*,*) '你好'".encode("utf-8"))[0], "write(*,*) '你好'")
        self.assertEqual(decode_source(b"\xef\xbb\xbf" + "中文".encode("utf-8"))[0], "中文")

    def test_legacy_gb18030_source_is_decoded_for_patching(self) -> None:
        raw = "! 旧注释\nwrite(*,*) 'English'\n".encode("gb18030")
        text, encoding = decode_source(raw)
        self.assertEqual(text, "! 旧注释\nwrite(*,*) 'English'\n")
        self.assertEqual(encoding, "gb18030")


if __name__ == "__main__":
    unittest.main()
