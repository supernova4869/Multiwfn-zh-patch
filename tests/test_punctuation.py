from __future__ import annotations

import pathlib
import sys
import unittest


PATCH_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATCH_ROOT))

from multiwfn_i18n.punctuation import (  # noqa: E402
    find_non_ascii_punctuation,
    normalize_format_punctuation,
    normalize_plain_punctuation,
)


class PlainPunctuationTests(unittest.TestCase):
    def test_sentence_separators_become_ascii_followed_by_one_space(self) -> None:
        self.assertEqual(normalize_plain_punctuation("完成！"), "完成! ")
        self.assertEqual(
            normalize_plain_punctuation("找不到该文件，请重新输入！"),
            "找不到该文件, 请重新输入! ",
        )
        self.assertEqual(
            normalize_plain_punctuation("错误：找不到文件。请重试；否则退出？"),
            "错误: 找不到文件. 请重试; 否则退出? ",
        )
        self.assertEqual(normalize_plain_punctuation("正在计算，请稍候……"), "正在计算, 请稍候... ")
        self.assertEqual(normalize_plain_punctuation("选项1、选项2、选项3"), "选项1, 选项2, 选项3")

    def test_existing_ascii_punctuation_gets_required_spaces_in_chinese_text(self) -> None:
        self.assertEqual(
            normalize_plain_punctuation("错误:找不到文件,请重试!"),
            "错误: 找不到文件, 请重试! ",
        )
        self.assertEqual(
            normalize_plain_punctuation("注意:所有量均为原子单位."),
            "注意: 所有量均为原子单位. ",
        )
        # Technical uses of ASCII punctuation are not mistaken for prose.
        self.assertEqual(normalize_plain_punctuation("例如 1,3-6,8 或 3.14。"), "例如 1,3-6,8 或 3.14. ")
        self.assertEqual(normalize_plain_punctuation("请检查 settings.ini 或 https://example.com/a:b"),
                         "请检查 settings.ini 或 https://example.com/a:b")
        self.assertEqual(normalize_plain_punctuation("正在加载新.fch文件与.33文件..."),
                         "正在加载新.fch文件与.33文件... ")

    def test_parentheses_brackets_and_quotes_use_english_marks_with_outside_spacing(self) -> None:
        self.assertEqual(normalize_plain_punctuation("使用（默认）值"), "使用 (默认) 值")
        self.assertEqual(normalize_plain_punctuation("不支持【STO】。"), "不支持 [STO]. ")
        self.assertEqual(normalize_plain_punctuation("输入“q”可返回"), '输入 "q" 可返回')
        self.assertEqual(normalize_plain_punctuation('参数为"x"时继续'), '参数为 "x" 时继续')
        self.assertEqual(normalize_plain_punctuation("功能(第1部分)完成"), "功能 (第1部分) 完成")

    def test_rare_marks_and_math_symbols_become_ascii(self) -> None:
        self.assertEqual(normalize_plain_punctuation("标准≥15%。"), "标准>=15%. ")
        self.assertEqual(normalize_plain_punctuation("Multiwfn —— 分析程序"), "Multiwfn -- 分析程序")
        self.assertEqual(normalize_plain_punctuation("选择“A”－“B”"), '选择 "A" - "B" ')
        self.assertEqual(normalize_plain_punctuation("状态＃1"), "状态#1")

    def test_no_non_ascii_punctuation_is_left(self) -> None:
        sample = "注意：使用（默认）值，“q”可返回；选项1、2！真的？请稍候……"
        result = normalize_plain_punctuation(sample)
        self.assertEqual([], list(find_non_ascii_punctuation(result)))


class FormatPunctuationTests(unittest.TestCase):
    def test_only_quoted_human_text_is_normalized_in_format_strings(self) -> None:
        source = "(/,' 错误：找不到文件。',i5,' （默认）：',f10.3)"
        self.assertEqual(
            normalize_format_punctuation(source),
            "(/,' 错误: 找不到文件. ',i5,' (默认): ',f10.3)",
        )
        # ASCII punctuation in edit descriptors and numeric separators is untouched.
        self.assertEqual(normalize_format_punctuation("(i5,', ',f8.4,' a.u.')"), "(i5,', ',f8.4,' a.u.')")

    def test_quotes_inside_a_fragment_are_doubled_when_needed(self) -> None:
        self.assertEqual(
            normalize_format_punctuation("(' 输入“q”返回')"),
            "(' 输入 \"q\" 返回')",
        )
        self.assertEqual(
            normalize_format_punctuation('(" 输入“q”返回")'),
            '(" 输入 ""q"" 返回")',
        )


if __name__ == "__main__":
    unittest.main()
