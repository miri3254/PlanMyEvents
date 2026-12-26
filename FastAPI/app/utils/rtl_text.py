"""Right-to-left paragraph for ReportLab: wrap by logical words first, reorder each line after.

ReportLab wraps left to right. Text that was reordered for display before wrapping therefore broke in the
wrong place: the first Hebrew word dropped to the last line. Here the lines are built from the real width
the paragraph gets (a table cell minus its padding), so ReportLab never has to wrap again.
"""
from __future__ import annotations

from typing import Callable
from xml.sax.saxutils import escape

from bidi.algorithm import get_display
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Paragraph
from reportlab.platypus.paragraph import cleanBlockQuotedText


def wrap_logical(text: str, font: str, size: float, width: float) -> list[str]:
    """Logical lines that fit `width`; a single word wider than the line is cut by characters."""
    lines: list[str] = []
    for raw_line in text.split("\n"):
        current = ""
        for word in raw_line.split():
            candidate = f"{current} {word}" if current else word
            if stringWidth(candidate, font, size) <= width:
                current = candidate
                continue
            if current:
                lines.append(current)
            while stringWidth(word, font, size) > width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and stringWidth(word[:cut], font, size) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            current = word
        lines.append(current)
    return lines


class RtlParagraph(Paragraph):
    """Paragraph whose markup is produced for the width it is actually given."""

    def __init__(self, text=None, style=None, bulletText=None, frags=None, markup: Callable[[float], str] | None = None, **kw):
        self._markup = markup
        self._built_width: float | None = None
        super().__init__("" if markup else text, style, bulletText, frags=frags, **kw)

    def _build(self, avail_width: float) -> None:
        if self._markup is None or self._built_width == avail_width:
            return
        style = self.style
        usable = avail_width - style.leftIndent - style.rightIndent - 0.5
        self._built_width = avail_width
        self._setup(self._markup(max(12.0, usable)), style, None, None, cleanBlockQuotedText)

    def wrap(self, availWidth, availHeight):
        self._build(availWidth)
        return super().wrap(availWidth, availHeight)

    def split(self, availWidth, availHeight):
        self._build(availWidth)
        return super().split(availWidth, availHeight)

    def minWidth(self):
        self._build(self._built_width or 1000.0)
        return super().minWidth()


def rtl_paragraph(text, style: ParagraphStyle) -> RtlParagraph:
    value = "" if text is None else str(text)

    def display(line: str) -> str:
        # Without Hebrew (a phone number, an English name) the line keeps its own direction.
        hebrew = any("\u0590" <= ch <= "\u05ff" for ch in line)
        return escape(str(get_display(line, base_dir="R" if hebrew else None)))

    def markup(width: float) -> str:
        lines = wrap_logical(value, style.fontName, style.fontSize, width)
        return "<br/>".join(display(line) for line in lines)

    return RtlParagraph(style=style, markup=markup)
