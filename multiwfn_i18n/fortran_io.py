"""Small Fortran free-form lexer for reversible display-string patches.

This is deliberately not a Fortran compiler.  It only recognizes enough of the
free-form lexical grammar to find character literals in stdout WRITE and PRINT
statements while retaining exact source offsets.  Other source text is never
rewritten.
"""

from __future__ import annotations

from dataclasses import dataclass


class SourceDecodeError(UnicodeError):
    """The source is neither UTF-8 nor the legacy GB18030 encoding."""


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    start: int
    end: int
    quote: str = ""
    value: str = ""


@dataclass(frozen=True)
class StringLiteral:
    """A character literal used for display, with offsets into decoded source."""

    value: str
    start: int
    end: int
    quote: str
    role: str


def _is_word_char(char: str) -> bool:
    return char.isascii() and (char.isalnum() or char == "_")


def decode_source(raw: bytes) -> tuple[str, str]:
    """Decode source bytes without newline conversion.

    The returned encoding is the original encoding.  Output files containing a
    translation are written as UTF-8 with BOM so Intel Fortran recognizes CJK
    literals regardless of the machine's ANSI code page.
    """

    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw[3:].decode("utf-8"), "utf-8-sig"
        except UnicodeDecodeError as exc:
            raise SourceDecodeError("invalid UTF-8 after BOM") from exc
    try:
        text = raw.decode("utf-8")
        return text, "utf-8"
    except UnicodeDecodeError:
        try:
            return raw.decode("gb18030"), "gb18030"
        except UnicodeDecodeError as exc:
            raise SourceDecodeError("neither valid UTF-8 nor GB18030") from exc


def encode_literal(quote: str, value: str) -> str:
    """Encode a decoded value with Fortran's doubled-delimiter escaping."""

    if quote not in ("'", '"'):
        raise ValueError("a Fortran character delimiter must be a single or double quote")
    return quote + value.replace(quote, quote + quote) + quote


def _consume_newline(source: str, index: int, line: int) -> tuple[int, int]:
    if source[index] == "\r" and index + 1 < len(source) and source[index + 1] == "\n":
        return index + 2, line + 1
    return index + 1, line + 1


def _skip_after_continuation(source: str, index: int, line: int) -> tuple[int, int]:
    """Skip line breaks, comments and blanks allowed after a trailing '&'."""

    length = len(source)
    while True:
        while index < length and source[index] in " \t\f\v":
            index += 1
        if index < length and source[index] == "!":
            while index < length and source[index] not in "\r\n":
                index += 1
            continue
        if index < length and source[index] in "\r\n":
            index, line = _consume_newline(source, index, line)
            continue
        break
    if index < length and source[index] == "&":
        index += 1
    return index, line


def _read_string(
    source: str, index: int, line: int
) -> tuple[int, int, _Token]:
    start = index
    quote = source[index]
    index += 1
    chars: list[str] = []
    closed = False
    length = len(source)
    while index < length:
        char = source[index]
        if char == quote:
            if index + 1 < length and source[index + 1] == quote:
                chars.append(quote)
                index += 2
                continue
            index += 1
            closed = True
            break
        if char in "\r\n":
            # A literal continued across lines must have a trailing '&' in the
            # character context.  Recovery for malformed input: stop here.
            break
        if char == "&":
            look = index + 1
            while look < length and source[look] in " \t\f\v":
                look += 1
            if look < length and source[look] in "\r\n":
                index, line = _consume_newline(source, look, line)
                while index < length and source[index] in " \t":
                    index += 1
                if index < length and source[index] == "&":
                    index += 1
                continue
            chars.append("&")
            index += 1
            continue
        chars.append(char)
        index += 1
    # For valid Fortran input, closed is always true.  Keep a token for an
    # unterminated literal instead of silently walking past the line.
    return index, line, _Token(
        "STRING" if closed else "UNTERMINATED_STRING",
        source[start:index],
        start,
        index,
        quote=quote,
        value="".join(chars),
    )


def _lex(source: str) -> list[_Token]:
    tokens: list[_Token] = []
    length = len(source)
    index = 0
    line = 1
    continuation_pending = False
    while index < length:
        char = source[index]
        if char in " \t\f\v":
            index += 1
            continue
        if char in "\r\n":
            start = index
            if continuation_pending:
                continuation_pending = False
                index, line = _consume_newline(source, index, line)
                index, line = _skip_after_continuation(source, index, line)
                continue
            end = (
                index + 2
                if char == "\r" and index + 1 < length and source[index + 1] == "\n"
                else index + 1
            )
            tokens.append(_Token("NEWLINE", source[start:end], start, end))
            index, line = _consume_newline(source, index, line)
            continue
        if char == "!":
            while index < length and source[index] not in "\r\n":
                index += 1
            continue
        if char == "&":
            # A trailing ampersand outside character context is a continuation
            # marker.  A leading '&' after a continued newline was consumed by
            # _skip_after_continuation.
            continuation_pending = True
            index += 1
            continue
        continuation_pending = False
        if char in "'\"":
            index, line, token = _read_string(source, index, line)
            tokens.append(token)
            continue
        if _is_word_char(char):
            start = index
            index += 1
            while index < length and _is_word_char(source[index]):
                index += 1
            tokens.append(_Token("WORD", source[start:index], start, index))
            continue
        if char == ";":
            tokens.append(_Token("SEMICOLON", char, index, index + 1))
            index += 1
            continue
        tokens.append(_Token("OTHER", char, index, index + 1))
        index += 1
    return tokens


def _statements(tokens: list[_Token]) -> list[list[_Token]]:
    statements: list[list[_Token]] = []
    current: list[_Token] = []
    for token in tokens:
        if token.kind in ("NEWLINE", "SEMICOLON"):
            if current:
                statements.append(current)
                current = []
        else:
            current.append(token)
    if current:
        statements.append(current)
    return statements


def _matching_paren(tokens: list[_Token], opening: int) -> int | None:
    depth = 0
    for index in range(opening, len(tokens)):
        token = tokens[index]
        if token.kind == "OTHER" and token.text == "(":
            depth += 1
        elif token.kind == "OTHER" and token.text == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _split_top_level(tokens: list[_Token]) -> list[list[_Token]]:
    items: list[list[_Token]] = []
    current: list[_Token] = []
    depth = 0
    for token in tokens:
        if token.kind == "OTHER" and token.text == "(":
            depth += 1
        elif token.kind == "OTHER" and token.text == ")":
            depth -= 1
        if token.kind == "OTHER" and token.text == "," and depth == 0:
            items.append(current)
            current = []
        else:
            current.append(token)
    items.append(current)
    return items


def _keyword(item: list[_Token]) -> str | None:
    if (
        len(item) >= 2
        and item[0].kind == "WORD"
        and item[1].kind == "OTHER"
        and item[1].text == "="
    ):
        return item[0].text.lower()
    return None


def _strings(tokens: list[_Token], role: str) -> list[StringLiteral]:
    return [
        StringLiteral(token.value, token.start, token.end, token.quote, role)
        for token in tokens
        if token.kind == "STRING"
    ]


def _process_write(statement: list[_Token], index: int) -> list[StringLiteral]:
    if index + 1 >= len(statement):
        return []
    opening = index + 1
    if not (statement[opening].kind == "OTHER" and statement[opening].text == "("):
        return []
    closing = _matching_paren(statement, opening)
    if closing is None:
        return []
    items = _split_top_level(statement[opening + 1:closing])
    if not items:
        return []

    unit: list[_Token] | None = None
    fmt: list[_Token] | None = None
    positional = 0
    for item in items:
        key = _keyword(item)
        if key is not None:
            rhs = item[2:]
            if key == "unit" and unit is None:
                unit = rhs
            elif key == "fmt" and fmt is None:
                fmt = rhs
        else:
            if positional == 0:
                if unit is None:
                    unit = item
                else:
                    if fmt is None:
                        fmt = item
                positional += 1
            elif positional == 1:
                if fmt is None:
                    fmt = item
                positional += 1
            else:
                positional += 1

    if unit is None or len(unit) != 1 or unit[0].text not in ("*", "6"):
        return []

    result: list[StringLiteral] = []
    if fmt is not None:
        result.extend(_strings(fmt, "format"))
    result.extend(_strings(statement[closing + 1:], "output"))
    return result


def _statement_literals(statement: list[_Token]) -> list[StringLiteral]:
    result: list[StringLiteral] = []
    for index, token in enumerate(statement):
        if token.kind != "WORD":
            continue
        keyword = token.text.lower()
        if keyword == "write":
            result.extend(_process_write(statement, index))
        elif keyword == "print":
            result.extend(_strings(statement[index + 1:], "print"))
        elif (
            keyword == "call"
            and index + 1 < len(statement)
            and statement[index + 1].kind == "WORD"
            and statement[index + 1].text.lower() == "menutitle"
        ):
            call_index = index + 2
            if call_index < len(statement) and statement[call_index].text == "(":
                closing = _matching_paren(statement, call_index)
                if closing is not None:
                    arguments = _split_top_level(statement[call_index + 1:closing])
                    if arguments:
                        result.extend(_strings(arguments[0], "title"))
    return result


def scan_stdout_literals(source: str) -> list[StringLiteral]:
    """Return display literals in source order.

    Only WRITE/PRINT statements directed to stdout are included.  For WRITE,
    the format expression is included (it may contain literal labels) and other
    control-list strings such as ADVANCE='no' are excluded.
    """

    result: list[StringLiteral] = []
    seen: set[tuple[int, int]] = set()
    for statement in _statements(_lex(source)):
        for literal in _statement_literals(statement):
            key = (literal.start, literal.end)
            if key not in seen:
                seen.add(key)
                result.append(literal)
    result.sort(key=lambda item: item.start)
    return result
