"""Build report templates in memory and fill their plain-text controls via Designer."""

from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.shared import Mm, Pt
from lxml import etree as ET

from .blocks import preview_report
from .designer import Designer
from .ooxml import W


@dataclass(frozen=True)
class ReportResult:
    docx: bytes | None
    errors: list[dict]


def _document():
    doc = Document()
    props = doc.core_properties
    props.author = props.comments = props.last_modified_by = ""
    props.created = props.modified = datetime.now(UTC)
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin, section.right_margin = Mm(30), Mm(10)
    section.top_margin, section.bottom_margin = Mm(15), Mm(10)

    def style(name, *, bold=True, size=14, align=Align.LEFT, keep=False):
        item = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        font = item.font
        font.name = "Times New Roman"
        font.size = Pt(size)
        font.bold = bold
        props = item.element.get_or_add_rPr()
        for script in ("cs", "eastAsia"):
            props.rFonts.set(W + script, font.name)
        ET.SubElement(props, W + "lang").set(W + "val", "uk-UA")
        fmt = item.paragraph_format
        fmt.alignment = align
        fmt.space_before = fmt.space_after = Pt(0)
        fmt.line_spacing = 0.9
        if keep:
            fmt.keep_together = True
        return fmt

    style("ReportGap", bold=False)
    style("ReportAddress").left_indent = Mm(105)
    style("ReportTitle", size=16, align=Align.CENTER)
    style("ReportBody", bold=False, align=Align.JUSTIFY).first_line_indent = Mm(12.7)
    style("ReportPosition", keep=True).right_indent = Mm(95)
    style("ReportRankName", keep=True).tab_stops.add_tab_stop(
        Mm(170), WD_TAB_ALIGNMENT.RIGHT
    )
    style("ReportRank", keep=True)
    style("ReportDetail", keep=True)
    style("ReportName", align=Align.RIGHT, keep=True)
    style("ReportDate", bold=False, keep=True)
    return doc


def _add_control(paragraph, fragment, number):
    node = ET.SubElement(paragraph._p, W + "sdt")
    props = ET.SubElement(node, W + "sdtPr")
    ET.SubElement(props, W + "id").set(W + "val", str(number))
    ET.SubElement(props, W + "tag").set(W + "val", fragment["tag"])
    ET.SubElement(props, W + "text")
    run = ET.SubElement(ET.SubElement(node, W + "sdtContent"), W + "r")
    ET.SubElement(run, W + "t").text = f"[{fragment['label']}]"


def _template(preview):
    doc = _document()
    choices = {}
    for report in preview["reports"]:
        for block in report["blocks"]:
            lines = block["lines"]
            for index, line in enumerate(lines, 1):
                paragraph = doc.add_paragraph(style=line["style"])
                if block["type"] == "signature" and index < len(lines):
                    paragraph.paragraph_format.keep_with_next = True
                for fragment in line["fragments"]:
                    if fragment["type"] == "text":
                        paragraph.add_run(fragment["value"])
                        continue
                    choices[fragment["slot"]] = fragment["choice"]
                    _add_control(paragraph, fragment, len(choices))
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue(), choices


def build_template(layout) -> bytes:
    """Return an unfilled DOCX. Only labels appear in the controls."""
    return _template(preview_report(layout, {}))[0]


def export_report(layout, values, *, corrections=None) -> ReportResult:
    preview = preview_report(layout, values, corrections=corrections)
    if preview["errors"]:
        return ReportResult(None, preview["errors"])
    template, choices = _template(preview)
    if not choices:
        return ReportResult(template, [])
    docx = Designer(template).export(
        choices, values, demo=False, test=True, corrections=corrections
    )
    return ReportResult(docx, [])
