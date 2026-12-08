"""Text helpers."""

from __future__ import annotations

from src.utils.text import normalize_whitespace, one_line

ZERO_WIDTH_SPACE = chr(0x200B)
NO_BREAK_SPACE = chr(0x00A0)


def test_normalize_whitespace_collapses_spaces_and_blank_lines() -> None:
    text = f"  Hello{NO_BREAK_SPACE}\t world  \r\n\r\n\r\n\r\nsecond{ZERO_WIDTH_SPACE} line \x07"
    assert normalize_whitespace(text) == "Hello world\n\nsecond line"


def test_normalize_whitespace_of_blank_text_is_empty() -> None:
    assert normalize_whitespace(" \n\t ") == ""


def test_one_line_flattens_and_cuts() -> None:
    assert one_line("a\nb   c", 20) == "a b c"
    cut = one_line("word " * 50, 20)
    assert len(cut) <= 20 and cut.endswith("...")
