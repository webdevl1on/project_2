"""Read conventional Word parts and edit only simple plain-text SDTs."""

import re
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as CompressionError

from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"
CONTENT_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
RUN_ELEMENTS = {W + tag for tag in ("rPr", "t", "br", "cr", "tab")}
MAX_SIZE = 64 * 1024 * 1024


class InvalidTemplate(ValueError):
    """The package cannot be processed as a supported DOCX."""


@dataclass(frozen=True)
class Control:
    tag: str
    part: str
    position: int
    supported: bool

    @property
    def code(self) -> str:
        return self.tag.partition("|")[0]

    @property
    def transform(self) -> str | None:
        _, separator, name = self.tag.partition("|")
        return name if separator else None


def _parse(data: bytes, root_name: str) -> ET._Element:
    parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype or root.tag != root_name:
        raise InvalidTemplate("Unexpected Word XML or DTD")
    return root


class Package:
    def __init__(self, data: bytes):
        self.parts: dict[str, bytes] = {}
        self.roots: dict[str, ET._Element] = {}
        if len(data) > MAX_SIZE:
            raise InvalidTemplate("DOCX too large")
        try:
            with ZipFile(BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 2048 or sum(e.file_size for e in entries) > MAX_SIZE:
                    raise InvalidTemplate("DOCX exceeds package limits")
                for entry in entries:
                    if (
                        entry.filename in self.parts
                        or entry.flag_bits & 1
                        or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    ):
                        raise InvalidTemplate("Duplicate, encrypted or unsupported ZIP entry")
                    self.parts[entry.filename] = archive.read(entry)
            if not {MAIN, "[Content_Types].xml", "_rels/.rels"} <= self.parts.keys():
                raise InvalidTemplate("Missing DOCX parts")
            types = _parse(self.parts["[Content_Types].xml"], CONTENT_TYPES + "Types")
            if not any(
                item.get("PartName") == "/" + MAIN and item.get("ContentType") == DOCX_TYPE
                for item in types.iterfind(CONTENT_TYPES + "Override")
            ):
                raise InvalidTemplate("Expected a DOCX main document")
            self.roots[MAIN] = _parse(self.parts[MAIN], W + "document")
            if self.roots[MAIN].find(W + "body") is None:
                raise InvalidTemplate("Missing document body")
            for name, content in self.parts.items():
                match = re.fullmatch(r"word/(header|footer)[0-9]*\.xml", name)
                if match:
                    self.roots[name] = _parse(
                        content, W + ("hdr" if match[1] == "header" else "ftr")
                    )
        except (
            BadZipFile,
            CompressionError,
            ET.XMLSyntaxError,
            UnicodeError,
            NotImplementedError,
        ) as exc:
            raise InvalidTemplate("Cannot read DOCX") from exc

    def controls(self, *, include_untagged: bool = False) -> Iterator[tuple[Control, ET._Element]]:
        for part, root in self.roots.items():
            for index, sdt in enumerate(root.iter(W + "sdt"), 1):
                props = sdt.find(W + "sdtPr")
                if props is None:
                    continue
                tag = props.find(W + "tag")
                if tag is not None or include_untagged:
                    code = tag.get(W + "val", "") if tag is not None else ""
                    yield Control(code, part, index, _supported(sdt, props)), sdt

    def save(self, changed: set[str]) -> bytes:
        output = BytesIO()
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in self.parts.items():
                if name in changed:
                    content = ET.tostring(
                        self.roots[name].getroottree(), encoding="UTF-8", xml_declaration=True
                    )
                archive.writestr(name, content)
        return output.getvalue()


def _container(sdt: ET._Element) -> ET._Element:
    content = sdt.find(W + "sdtContent")
    if len(content) == 1 and content[0].tag == W + "p":
        return content[0]
    return content


def _supported(sdt: ET._Element, props: ET._Element, *, plain_only=True) -> bool:
    # Word can overwrite data-bound text when opening the document.
    if (
        (plain_only and props.find(W + "text") is None)
        or sdt.find(W + "sdtContent") is None
        or next(sdt.iterancestors(W + "sdt"), None) is not None
        or any(ET.QName(p).localname == "dataBinding" for p in props if isinstance(p.tag, str))
    ):
        return False
    container = _container(sdt)
    for run in container:
        if container.tag == W + "p" and run.tag == W + "pPr":
            continue
        if run.tag != W + "r" or any(child.tag not in RUN_ELEMENTS for child in run):
            return False
        if any(
            br.get(W + "type", "textWrapping") != "textWrapping" for br in run.iterfind(W + "br")
        ):
            return False
    return True


def can_convert_to_text(sdt: ET._Element) -> bool:
    """Only simple default rich controls with no binding or specialized control type."""
    props = sdt.find(W + "sdtPr")
    allowed = {W + name for name in ("rPr", "id", "tag", "alias", "placeholder", "showingPlcHdr")}
    return all(child.tag in allowed for child in props) and _supported(sdt, props, plain_only=False)


def replace_text(sdt: ET._Element, value: str) -> None:
    """Keep the paragraph and run properties, including the first run's style."""
    props = sdt.find(W + "sdtPr")
    placeholder = props.find(W + "showingPlcHdr")
    if placeholder is not None:
        props.remove(placeholder)
    container = _container(sdt)
    if (
        not len(container)
        and container.tag == W + "sdtContent"
        and sdt.getparent().tag in {W + "body", W + "hdr", W + "ftr", W + "tc"}
    ):
        container = ET.SubElement(container, W + "p")
    runs = container.findall(W + "r")
    if not runs:
        runs.append(ET.SubElement(container, W + "r"))
    for run in runs:
        if placeholder is not None:
            style = run.find(W + "rPr/" + W + "rStyle")
            if style is not None and style.get(W + "val") == "PlaceholderText":
                style.getparent().remove(style)
        for child in list(run):
            if child.tag != W + "rPr":
                run.remove(child)
    target = runs[0]
    default_style = props.find(W + "rPr")
    run_style = target.find(W + "rPr")
    if default_style is not None and (run_style is None or len(run_style) == 0):
        if run_style is not None:
            target.remove(run_style)
        target.append(deepcopy(default_style))

    for piece in re.split(r"(\r\n?|\n|\t)", value):
        if piece == "\t":
            ET.SubElement(target, W + "tab")
        elif piece in ("\r", "\n", "\r\n"):
            ET.SubElement(target, W + "br")
        elif piece or not value:
            text = ET.SubElement(target, W + "t")
            text.set(SPACE, "preserve")
            text.text = piece
