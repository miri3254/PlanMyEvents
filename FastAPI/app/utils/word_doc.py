"""The same building blocks as branded_pdf, for a Word file: every event document is built once
(EventDocumentsService) and printed by either module. Each block is a function that writes itself
into the document or a table cell."""
from __future__ import annotations

from io import BytesIO
from typing import Callable, Iterable, Optional, Sequence

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from app.utils.branded_pdf import CONTENT_W, PAGE_H, PAGE_W, SIDE, letterhead_jpeg

Block = Callable[[object], None]
FONT = "Arial"
ORANGE, HEAD_BG, LINE = "F7931E", "FDF0E1", "E5C9A8"
# size, bold, colour
KINDS = {"title": (20, True, None), "subtitle": (12, False, "6B7280"), "h2": (13, True, "FFFFFF"), "label": (10, True, None),
         "cell": (10, False, None), "small": (9, False, "6B7280"), "head": (10, True, None), "body": (11, False, None), "note": (10.5, False, "9A3412")}
CONTENT_CM = CONTENT_W / 72 * 2.54


def _write(target, text, kind: str = "cell", align=None, runs: Optional[Sequence[tuple[str, frozenset]]] = None):
    """One RTL paragraph; `target` is the document or a cell (whose first empty paragraph is used)."""
    first = target.paragraphs[0] if hasattr(target, "_tc") and len(target.paragraphs) == 1 and not target.paragraphs[0].runs else None
    paragraph = first or target.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    if align is not None:
        paragraph.alignment = align
    size, bold, color = KINDS[kind]
    for value, marks in runs or [(str(text if text is not None else ""), frozenset())]:
        for index, line in enumerate(value.split("\n")):
            run = paragraph.add_run()
            if index:
                run.add_break()
            run.add_text(line)
            _style(run, size, bold or "bold" in marks, color, marks)
    return paragraph


def _style(run, size, bold, color, marks=frozenset()):
    run.font.name, run.font.size, run.font.bold = FONT, Pt(size), bold
    run.font.underline, run.font.strike = "underline" in marks or None, "strike" in marks or None
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    props = run._r.get_or_add_rPr()
    props.rFonts.set(qn("w:cs"), FONT)
    if "highlight" in marks:
        props.append(parse_xml(f'<w:highlight {nsdecls("w")} w:val="yellow"/>'))
    # Hebrew takes its weight and size from the "complex script" settings
    if bold:
        run.font.cs_bold = True
    size_cs = OxmlElement("w:szCs")
    size_cs.set(qn("w:val"), str(int(size * 2)))
    props.append(size_cs)
    run.font.rtl = True


def _shade(cell, color: str) -> None:
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{color}"/>'))


def _new_table(target, rows: int, widths_cm: Sequence[float], borders: bool = True):
    table = target.add_table(rows, len(widths_cm))
    table.autofit = False
    props = table._tbl.tblPr
    props.append(OxmlElement("w:bidiVisual"))
    if borders:
        sides = "".join(f'<w:{side} w:val="single" w:sz="4" w:color="{LINE}"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
        props.append(parse_xml(f'<w:tblBorders {nsdecls("w")}>{sides}</w:tblBorders>'))
    for index, width in enumerate(widths_cm):
        table.columns[index].width = Cm(width)
        for cell in table.columns[index].cells:
            cell.width = Cm(width)
    return table


def _scaled(widths_cm: Sequence[float]) -> list[float]:
    total = sum(widths_cm)
    return [w * CONTENT_CM / total for w in widths_cm]


def _fill(cell, value, kind: str) -> None:
    if callable(value):
        value(cell)
    elif isinstance(value, list):
        for part in value:
            part(cell)
    else:
        _write(cell, value, kind)


def _repeat_header(row) -> None:
    row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def _keep_whole(row) -> None:
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))


# ── blocks (same names and arguments as branded_pdf) ──────────────────

def title(text: str, subtitle: Optional[str] = None) -> list[Block]:
    def draw(target):
        _write(target, text, "title", WD_ALIGN_PARAGRAPH.CENTER)
        if subtitle:
            _write(target, subtitle, "subtitle", WD_ALIGN_PARAGRAPH.CENTER)
    return [draw]


def section(text: str) -> Block:
    def draw(target):
        cell = _new_table(target, 1, [CONTENT_CM], borders=False).cell(0, 0)
        _shade(cell, ORANGE)
        _write(cell, text, "h2").paragraph_format.keep_with_next = True
        gap(3)(target)
    return draw


def info_grid(pairs, columns: int = 2) -> Block:
    pairs = [(k, v) for k, v in pairs if v not in (None, "", [])]

    def draw(target):
        if not pairs:
            return
        table = _new_table(target, -(-len(pairs) // columns), _scaled([2.9, 5] * columns))
        for index, (label, value) in enumerate(pairs):
            row, column = divmod(index, columns)
            _write(table.cell(row, column * 2), label, "label")
            _write(table.cell(row, column * 2 + 1), value, "cell")
    return draw


def table(headers, rows: Iterable, widths_cm, checkbox: bool = False, small_cols=(), checkbox_label: str = "סומן") -> Block:
    return grouped_table(headers, [(None, rows)], widths_cm, checkbox, small_cols, checkbox_label)


def grouped_table(headers, groups, widths_cm, checkbox: bool = False, small_cols=(), checkbox_label: str = "סומן") -> Block:
    headers = [*headers, *([checkbox_label] if checkbox else [])]
    widths = _scaled([*widths_cm, *([1.5] if checkbox else [])])
    groups = [(name, [list(row) for row in rows]) for name, rows in groups]

    def draw(target):
        result = _new_table(target, 1, widths)
        for index, text in enumerate(headers):
            _write(result.cell(0, index), text, "head")
            _shade(result.cell(0, index), HEAD_BG)
        _repeat_header(result.rows[0])
        for name, rows in groups:
            if name:
                cells = result.add_row().cells
                band = cells[0].merge(cells[-1])
                _shade(band, HEAD_BG)
                _write(band, name, "head").paragraph_format.keep_with_next = True
            for row in rows:
                line = result.add_row()
                _keep_whole(line)
                for index, value in enumerate([*row, *([""] if checkbox else [])]):
                    line.cells[index].width = Cm(widths[index])
                    _fill(line.cells[index], value, "small" if index in small_cols else "cell")
    return draw


def cell(name: str, *details: tuple[str, str]) -> list[Block]:
    """A bold first line and further lines [(text, kind)] in one table cell."""
    return [paragraph(name, "label"), *[paragraph(text, kind) for text, kind in details if text]]


def checklist(items: Iterable[str]) -> Block:
    items = [item for item in items if item]

    def draw(target):
        for item in items:
            _write(target, f"☐  {item}", "body")
    return draw


def paragraph(text: str, kind: str = "body") -> Block:
    return lambda target: _write(target, text, kind) and None


def write_line(height: float = 20) -> Block:
    """An empty line to write on by hand."""
    def draw(target):
        line = target.add_paragraph()
        space = line.paragraph_format
        space.space_before, space.space_after, space.line_spacing = Pt(height), Pt(2), Pt(2)
        line._p.get_or_add_pPr().append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="4" w:space="1" w:color="6B7280"/></w:pBdr>'))
    return draw


def rich(html: str | None, kind: str = "body", width: float = 0) -> list[Block]:
    from app.utils.rich_text import to_blocks

    def block_drawer(block):
        def draw(target):
            for index, runs in enumerate(block["lines"]):
                marker = [(f"{block['marker']} ", frozenset())] if block["marker"] and not index else []
                _write(target, "", kind, runs=[*marker, *runs])
        return draw
    return [block_drawer(block) for block in to_blocks(html)]


def titled(heading: str, *parts) -> list[Block]:
    return [section(heading), *parts]


def block(*parts) -> list:
    return list(parts)


def new_page() -> Block:
    return lambda target: target.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def gap(height: float = 8) -> Block:
    def draw(target):
        space = target.add_paragraph().paragraph_format
        space.space_before = space.space_after = Pt(0)
        space.line_spacing = Pt(max(1, height))
    return draw


def _flatten(parts) -> Iterable[Block]:
    for part in parts:
        if isinstance(part, (list, tuple)):
            yield from _flatten(part)
        elif part is not None:
            yield part


def _background(header, first: bool, top: float) -> None:
    """The letterhead as a full-page picture behind the text."""
    paragraph_ = header.paragraphs[0]
    picture = paragraph_.add_run().add_picture(BytesIO(letterhead_jpeg(first)), width=Pt(PAGE_W), height=Pt(PAGE_H))
    inline = picture._inline
    graphic = inline.find(qn("a:graphic"))
    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp", "a", "r")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" '
        'behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{inline.extent.cx}" cy="{inline.extent.cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        f'<wp:docPr id="{1 if first else 2}" name="letterhead"/><wp:cNvGraphicFramePr/></wp:anchor>')
    anchor.append(graphic)
    inline.getparent().replace(inline, anchor)
    # The text starts below the letterhead's own head
    space = paragraph_.paragraph_format
    space.space_before = space.space_after = Pt(0)
    space.line_spacing = Pt(top)


def build(parts: list, footer_text: str = "", plain: bool = False) -> BytesIO:
    document = Document()
    page = document.sections[0]
    page.page_width, page.page_height = Pt(PAGE_W), Pt(PAGE_H)
    page.left_margin = page.right_margin = Pt(SIDE)
    page.header_distance = page.footer_distance = Pt(0 if not plain else 20)
    page.top_margin, page.bottom_margin = Pt(36), Pt(44)
    if not plain:
        page.different_first_page_header_footer = True
        _background(page.first_page_header, True, 185)
        _background(page.header, False, 135)
        space = page.first_page_footer.paragraphs[0].paragraph_format
        space.line_spacing = Pt(135)
    if footer_text:
        _write(page.footer, footer_text, "small")
        if not plain:
            page.footer_distance = Pt(24)
    document.core_properties.title = footer_text
    for part in _flatten(parts):
        part(document)
    out = BytesIO()
    document.save(out)
    out.seek(0)
    return out
