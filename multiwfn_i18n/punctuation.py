"""Canonicalize punctuation in localized display text.

The default Chinese translations use ASCII/English punctuation.  Sentence
separators are followed by one space; parentheses, brackets and quotation
marks stay tight around their contents and receive spacing outside when
adjacent to Han text.  Fortran edit descriptors and technical punctuation
inside numbers, paths, URLs and file names are left untouched.
"""

from __future__ import annotations

import re
import unicodedata


_SEPARATORS = ",;:!?"
_OPENERS = "(["
_CLOSERS = ")]"
_CLOSING_CONTEXT = "\"')]}"

_DIRECT = {
    "（": "(", "）": ")", "【": "[", "】": "]", "“": '"', "”": '"',
    "＃": "#", "＋": "+", "＝": "=", "／": "/", "＼": "\\",
    "＜": "<", "＞": ">", "＆": "&", "％": "%", "＠": "@",
    "｀": "`", "｜": "|", "～": "~", "＾": "^", "＿": "_",
}

_ASCII_SEPARATORS = {
    "：": ": ", "，": ", ", "。": ". ", "！": "! ", "？": "? ",
    "；": "; ", "、": ", ",
}


def _is_han(char: str) -> bool:
    code = ord(char)
    return 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF or 0xF900 <= code <= 0xFAFF


def find_non_ascii_punctuation(text: str) -> list[str]:
    """Return non-ASCII punctuation/symbol characters that should be normalized."""
    found: list[str] = []
    for char in text:
        if ord(char) < 128:
            continue
        if unicodedata.category(char).startswith("P") or char in "≥≤＞＜＝＋－×÷":
            if char not in found:
                found.append(char)
    return found


def _space_natural_punctuation(text: str) -> str:
    # Existing three-dot ellipses are sentence punctuation too.
    text = re.sub(r"\.{3,}[ \t]*", "... ", text)
    out: list[str] = []
    in_quote = False
    length = len(text)
    for index, char in enumerate(text):
        next_char = text[index + 1] if index + 1 < length else ""
        prev = out[-1] if out else ""
        if char == '"':
            if not in_quote:
                if prev and _is_han(prev):
                    out.append(" ")
                out.append(char)
                in_quote = True
            else:
                out.append(char)
                in_quote = False
                if index + 1 == length:
                    out.append(" ")
                elif next_char and not next_char.isspace() and next_char not in ".,;:!?)]}":
                    out.append(" ")
            continue
        if char in _OPENERS:
            if prev and _is_han(prev):
                out.append(" ")
            out.append(char)
            continue
        if char in _CLOSERS:
            out.append(char)
            if index + 1 == length:
                out.append(" ")
            elif next_char and not next_char.isspace() and next_char not in ".,;:!?)]}":
                out.append(" ")
            continue
        if char in _SEPARATORS:
            out.append(char)
            natural = bool(
                (prev and (_is_han(prev) or prev in _CLOSING_CONTEXT))
                or (next_char and _is_han(next_char))
            )
            if natural:
                if not next_char:
                    out.append(" ")
                elif not next_char.isspace() and next_char not in _CLOSING_CONTEXT:
                    out.append(" ")
            continue
        if char == ".":
            # Skip a dot already handled as part of an ASCII ellipsis run.
            prev_char = text[index - 1] if index else ""
            if (next_char and next_char in ".,") or prev_char == ".":
                out.append(char)
                continue
            # A dot directly followed by a letter/digit is technical syntax
            # (new.fch, .33 file, settings.ini), even when a Chinese word is
            # directly before it because of source grammar.
            if next_char and next_char.isascii() and next_char.isalnum():
                out.append(char)
                continue
            natural = bool(
                (prev and (_is_han(prev) or prev in _CLOSING_CONTEXT))
                or (next_char and _is_han(next_char))
            )
            if natural:
                if not next_char:
                    out.append(". ")
                elif not next_char.isspace() and next_char not in _CLOSING_CONTEXT:
                    out.append(". ")
                else:
                    out.append(char)
            else:
                out.append(char)
            continue
        out.append(char)
    return "".join(out)


def normalize_plain_punctuation(text: str) -> str:
    """Normalize a plain (non-format) Chinese display string."""
    # Two-character Chinese marks are handled as sequences first.
    text = re.sub(r"……\s*", "... ", text)
    text = re.sub(r"…\s*", "... ", text)
    text = re.sub(r"——\s*", "-- ", text)
    text = re.sub(r"—\s*", "- ", text)
    text = re.sub(r"－\s*", "- ", text)
    text = text.replace("≥", ">=").replace("≤", "<=")
    text = text.replace("·", ". ")
    # Sentence separators consume old (possibly repeated) whitespace after them
    # and are emitted once as an ASCII mark plus exactly one space.
    text = re.sub(r"([，。！？；：、])\s*", lambda m: _ASCII_SEPARATORS[m.group(1)], text)
    text = text.translate(str.maketrans(_DIRECT))
    return _space_natural_punctuation(text)


def _format_fragments(text: str) -> list[tuple[int, int, str, str]]:
    """Return (start, end, quote, decoded) spans of quoted text inside a format."""
    result: list[tuple[int, int, str, str]] = []
    index = 0
    length = len(text)
    while index < length:
        quote = text[index]
        if quote not in "'\"":
            index += 1
            continue
        index += 1
        start = index
        chars: list[str] = []
        closed = False
        while index < length:
            char = text[index]
            if char == quote:
                if index + 1 < length and text[index + 1] == quote:
                    chars.append(quote)
                    index += 2
                    continue
                result.append((start - 1, index + 1, quote, "".join(chars)))
                index += 1
                closed = True
                break
            chars.append(char)
            index += 1
        if not closed:
            raise ValueError("unterminated quoted fragment in format literal")
    return result


def normalize_format_punctuation(text: str) -> str:
    """Normalize quoted text fragments only; leave descriptors byte-for-byte intact."""
    fragments = _format_fragments(text)
    if not fragments:
        return text
    pieces: list[str] = []
    position = 0
    for start, end, quote, decoded in fragments:
        pieces.append(text[position:start])
        raw = text[start:end]
        if not any(_is_han(char) or find_non_ascii_punctuation(char) for char in decoded):
            pieces.append(raw)
        else:
            normalized = normalize_plain_punctuation(decoded)
            pieces.append(quote + normalized.replace(quote, quote + quote) + quote)
        position = end
    pieces.append(text[position:])
    return "".join(pieces)
