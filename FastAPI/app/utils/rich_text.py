"""Small rich-text subset for caterer-editable document text (user 2026-11-30).

Allowed: paragraphs, line breaks, numbered/bulleted lists, bold, underline, strikethrough,
highlight (<mark>). Everything else is unwrapped (text kept, tag dropped). No attributes.
`sanitize` is applied on every save; `to_blocks` feeds the PDF renderer.
"""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser

_INLINE = {"b": "b", "strong": "b", "u": "u", "s": "s", "strike": "s", "del": "s", "mark": "mark"}
_BLOCK = {"p": "p", "div": "p", "li": "li", "ul": "ul", "ol": "ol"}
_STYLE_OF = {"b": "bold", "u": "underline", "s": "strike", "mark": "highlight"}


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.out.append("<br>")
            return
        name = _INLINE.get(tag) or _BLOCK.get(tag)
        if tag == "span":
            style = (dict(attrs).get("style") or "").replace(" ", "").lower()
            if "background" in style and "transparent" not in style:
                name = "mark"
            elif "font-weight:bold" in style or "font-weight:700" in style:
                name = "b"
            elif "line-through" in style:
                name = "s"
            elif "underline" in style:
                name = "u"
        self.stack.append(name or "")
        if name:
            self.out.append(f"<{name}>")

    def handle_endtag(self, tag):
        if tag == "br" or not self.stack:
            return
        name = self.stack.pop()
        if name:
            self.out.append(f"</{name}>")

    def handle_data(self, data):
        self.out.append(escape(data, quote=False))


def sanitize(html: str | None) -> str:
    parser = _Sanitizer()
    parser.feed(html or "")
    parser.close()
    while parser.stack:
        name = parser.stack.pop()
        if name:
            parser.out.append(f"</{name}>")
    return "".join(parser.out).strip()


class _Blocks(HTMLParser):
    """Turns sanitized HTML into blocks: {"marker": "1." | "•" | None, "lines": [[(text, styles)]]}."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.styles: list[str] = []
        self.lists: list[list] = []  # [kind, counter]
        self.current: dict | None = None

    def _block(self, marker=None) -> dict:
        if self.current is None:
            self.current = {"marker": marker, "lines": [[]]}
            self.blocks.append(self.current)
        return self.current

    def _close(self):
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self._block()["lines"].append([])
        elif tag in ("p", "div"):
            self._close()
        elif tag in ("ul", "ol"):
            self._close()
            self.lists.append([tag, 0])
        elif tag == "li":
            self._close()
            marker = "•"
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                marker = f"{self.lists[-1][1]}."
            self._block(marker)
        elif tag in _STYLE_OF:
            self.styles.append(_STYLE_OF[tag])

    def handle_endtag(self, tag):
        if tag in ("p", "div", "li"):
            self._close()
        elif tag in ("ul", "ol"):
            self._close()
            if self.lists:
                self.lists.pop()
        elif tag in _STYLE_OF and _STYLE_OF[tag] in self.styles:
            self.styles.reverse()
            self.styles.remove(_STYLE_OF[tag])
            self.styles.reverse()

    def handle_data(self, data):
        if not data.strip() and self.current is None:
            return
        self._block()["lines"][-1].append((data.replace("\n", " "), frozenset(self.styles)))


def to_blocks(html: str | None) -> list[dict]:
    parser = _Blocks()
    parser.feed(sanitize(html))
    parser.close()
    blocks = []
    for block in parser.blocks:
        lines = [line for line in block["lines"] if "".join(text for text, _ in line).strip()]
        if lines:
            blocks.append({"marker": block["marker"], "lines": lines})
    return blocks


def plain_text(html: str | None) -> str:
    return "\n".join(
        " ".join(filter(None, [block["marker"] or "", " ".join("".join(t for t, _ in line).strip() for line in block["lines"])]))
        for block in to_blocks(html)
    )
