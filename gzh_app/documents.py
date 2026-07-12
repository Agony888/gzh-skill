from __future__ import annotations

import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote


SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".docx", ".pdf", ".html", ".htm"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.parts.append(text)


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _read_html(path: Path) -> str:
    parser = _TextExtractor()
    parser.feed(_read_text(path))
    return "\n\n".join(parser.parts)


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("当前程序未包含 PDF 解析组件。") from exc
    reader = PdfReader(str(path))
    chunks = [page.extract_text() or "" for page in reader.pages]
    text = "\n\n".join(x.strip() for x in chunks if x.strip())
    if not text:
        raise RuntimeError("PDF 没有可提取文字；扫描版 PDF 需要先进行 OCR。")
    return text


def _read_docx(path: Path, media_dir: Path) -> str:
    """Extract a DOCX into portable Markdown without third-party dependencies."""

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    V = "{urn:schemas-microsoft-com:vml}"
    M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

    def enabled(props: ET.Element | None, name: str) -> bool:
        element = props.find(f"{W}{name}") if props is not None else None
        if element is None:
            return False
        return (element.get(f"{W}val") or "1").lower() not in {"0", "false", "off", "none"}

    def format_text(value: str, props: ET.Element | None) -> str:
        if not value:
            return ""
        match = re.fullmatch(r"(\s*)(.*?)(\s*)", value, re.S)
        if not match or not match.group(2):
            return value
        leading, core, trailing = match.groups()
        bold = enabled(props, "b")
        italic = enabled(props, "i")
        underline = enabled(props, "u")
        strike = enabled(props, "strike") or enabled(props, "dstrike")
        if bold and italic:
            core = f"***{core}***"
        elif bold:
            core = f"**{core}**"
        elif italic:
            core = f"*{core}*"
        if underline:
            core = f"<u>{core}</u>"
        if strike:
            core = f"~~{core}~~"
        return leading + core + trailing

    def relationship_path(target: str) -> str:
        if target.startswith("/"):
            return target.lstrip("/")
        return posixpath.normpath(posixpath.join("word", target))

    def markdown_target(target: str) -> str:
        # Parentheses and spaces must be percent-encoded inside Markdown links.
        return quote(target, safe="/:#?&=@!$'*+,;%-._~")

    try:
        with zipfile.ZipFile(path) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))

            headings: dict[str, int] = {}
            style_lists: dict[str, tuple[str, int]] = {}
            try:
                styles = ET.fromstring(archive.read("word/styles.xml"))
                for style in styles.iter(f"{W}style"):
                    sid = style.get(f"{W}styleId") or ""
                    name_el = style.find(f"{W}name")
                    name = (name_el.get(f"{W}val") if name_el is not None else "") or ""
                    match = re.search(r"(?:heading|标题)\s*([1-6])", name, re.I)
                    match = match or re.search(r"(?:heading|标题)\s*([1-6])", sid, re.I)
                    if match:
                        headings[sid] = int(match.group(1))
                    num_pr = style.find(f"{W}pPr/{W}numPr")
                    if num_pr is not None:
                        num_id_el = num_pr.find(f"{W}numId")
                        ilvl_el = num_pr.find(f"{W}ilvl")
                        num_id = num_id_el.get(f"{W}val") if num_id_el is not None else ""
                        try:
                            ilvl = int(ilvl_el.get(f"{W}val") or "0") if ilvl_el is not None else 0
                        except ValueError:
                            ilvl = 0
                        if num_id and num_id != "0":
                            style_lists[sid] = (num_id, ilvl)
            except (KeyError, ET.ParseError):
                pass

            image_rels: dict[str, str] = {}
            hyperlink_rels: dict[str, str] = {}
            try:
                rel_root = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
                for rel in rel_root:
                    rel_id = rel.get("Id") or ""
                    target = rel.get("Target") or ""
                    rel_type = rel.get("Type") or ""
                    if rel_type.endswith("/image") or "media/" in target:
                        image_rels[rel_id] = relationship_path(target)
                    elif rel_type.endswith("/hyperlink"):
                        hyperlink_rels[rel_id] = target
            except (KeyError, ET.ParseError):
                pass

            abstract_levels: dict[str, dict[int, str]] = {}
            numberings: dict[str, str] = {}
            numbering_overrides: dict[tuple[str, int], str] = {}
            try:
                numbering = ET.fromstring(archive.read("word/numbering.xml"))
                for abstract in numbering.findall(f"{W}abstractNum"):
                    abstract_id = abstract.get(f"{W}abstractNumId") or ""
                    levels: dict[int, str] = {}
                    for level in abstract.findall(f"{W}lvl"):
                        try:
                            ilvl = int(level.get(f"{W}ilvl") or "0")
                        except ValueError:
                            ilvl = 0
                        fmt_el = level.find(f"{W}numFmt")
                        levels[ilvl] = (fmt_el.get(f"{W}val") if fmt_el is not None else "") or "bullet"
                    abstract_levels[abstract_id] = levels
                for numbering_instance in numbering.findall(f"{W}num"):
                    num_id = numbering_instance.get(f"{W}numId") or ""
                    abstract_el = numbering_instance.find(f"{W}abstractNumId")
                    abstract_id = abstract_el.get(f"{W}val") if abstract_el is not None else ""
                    if num_id and abstract_id:
                        numberings[num_id] = abstract_id
                    for override in numbering_instance.findall(f"{W}lvlOverride"):
                        try:
                            ilvl = int(override.get(f"{W}ilvl") or "0")
                        except ValueError:
                            ilvl = 0
                        fmt_el = override.find(f"{W}lvl/{W}numFmt")
                        if fmt_el is not None:
                            numbering_overrides[(num_id, ilvl)] = fmt_el.get(f"{W}val") or "bullet"
            except (KeyError, ET.ParseError):
                pass

            def load_notes(member: str, element_name: str) -> dict[str, str]:
                try:
                    root = ET.fromstring(archive.read(member))
                except (KeyError, ET.ParseError):
                    return {}
                notes: dict[str, str] = {}
                for element in root.findall(f"{W}{element_name}"):
                    note_id = element.get(f"{W}id") or ""
                    if not note_id or note_id.startswith("-"):
                        continue
                    text = "".join(node.text or "" for node in element.iter(f"{W}t")).strip()
                    if text:
                        notes[note_id] = text
                return notes

            footnotes = load_notes("word/footnotes.xml", "footnote")
            endnotes = load_notes("word/endnotes.xml", "endnote")
            comments = load_notes("word/comments.xml", "comment")
            used_footnotes: list[str] = []
            used_endnotes: list[str] = []
            used_comments: list[str] = []
            image_number = 0

            def extract_image(rel_id: str, alt: str = "") -> str:
                nonlocal image_number
                source = image_rels.get(rel_id)
                if not source:
                    return ""
                try:
                    content = archive.read(source)
                except KeyError:
                    return ""
                image_number += 1
                filename = f"{image_number:02d}-{posixpath.basename(source)}"
                media_dir.mkdir(parents=True, exist_ok=True)
                (media_dir / filename).write_bytes(content)
                relative_target = f"{media_dir.name}/{filename}"
                safe_alt = alt.replace("[", "\\[").replace("]", "\\]")
                return f"![{safe_alt}]({markdown_target(relative_target)})"

            def render_images(node: ET.Element) -> str:
                alt = ""
                for descendant in node.iter():
                    if descendant.tag.endswith("}docPr"):
                        alt = descendant.get("descr") or descendant.get("title") or ""
                        break
                rendered: list[str] = []
                for descendant in node.iter():
                    if descendant.tag == f"{A}blip":
                        rendered.append(extract_image(descendant.get(f"{R}embed") or "", alt))
                    elif descendant.tag == f"{V}imagedata":
                        rendered.append(extract_image(descendant.get(f"{R}id") or "", alt))
                return "".join(part for part in rendered if part)

            def render_textboxes(node: ET.Element) -> str:
                paragraphs: list[str] = []
                for box in node.iter(f"{W}txbxContent"):
                    for paragraph in box.iter(f"{W}p"):
                        value = "".join(item.text or "" for item in paragraph.iter(f"{W}t")).strip()
                        if value:
                            paragraphs.append(value)
                if not paragraphs:
                    return ""
                return "\n\n" + "\n".join(f"> {value}" for value in paragraphs) + "\n\n"

            def render_run(run: ET.Element) -> str:
                props = run.find(f"{W}rPr")
                parts: list[str] = []
                for child in run:
                    if child.tag == f"{W}rPr":
                        continue
                    if child.tag in {f"{W}t", f"{W}delText"}:
                        parts.append(format_text(child.text or "", props))
                    elif child.tag == f"{W}tab":
                        parts.append("\t")
                    elif child.tag == f"{W}br":
                        if (child.get(f"{W}type") or "").lower() == "page":
                            parts.append("\n\n---\n\n")
                        else:
                            parts.append("  \n")
                    elif child.tag == f"{W}cr":
                        parts.append("  \n")
                    elif child.tag == f"{W}noBreakHyphen":
                        parts.append("‑")
                    elif child.tag == f"{W}softHyphen":
                        parts.append("\u00ad")
                    elif child.tag == f"{W}footnoteReference":
                        note_id = child.get(f"{W}id") or ""
                        if note_id in footnotes:
                            used_footnotes.append(note_id)
                            parts.append(f"[^fn{note_id}]")
                    elif child.tag == f"{W}endnoteReference":
                        note_id = child.get(f"{W}id") or ""
                        if note_id in endnotes:
                            used_endnotes.append(note_id)
                            parts.append(f"[^en{note_id}]")
                    elif child.tag == f"{W}commentReference":
                        note_id = child.get(f"{W}id") or ""
                        if note_id in comments:
                            used_comments.append(note_id)
                            parts.append(f"〔批注{note_id}〕")
                    elif child.tag in {f"{M}oMath", f"{M}oMathPara"}:
                        formula = "".join(item.text or "" for item in child.iter(f"{M}t")).strip()
                        parts.append(f"`[公式：{formula or 'Word 公式'}]`")
                    elif child.tag in {f"{W}drawing", f"{W}pict", f"{W}object"}:
                        parts.append(render_images(child) + render_textboxes(child))
                return "".join(parts)

            def render_inline(node: ET.Element) -> str:
                if node.tag == f"{W}r":
                    return render_run(node)
                if node.tag == f"{W}hyperlink":
                    content = "".join(render_inline(child) for child in node)
                    rel_id = node.get(f"{R}id") or ""
                    target = hyperlink_rels.get(rel_id)
                    anchor = node.get(f"{W}anchor") or ""
                    if not target and anchor:
                        target = f"#{anchor}"
                    return f"[{content}]({markdown_target(target)})" if content and target else content
                if node.tag == f"{W}fldSimple":
                    content = "".join(render_inline(child) for child in node)
                    instruction = node.get(f"{W}instr") or ""
                    match = re.search(r'HYPERLINK\s+"([^"]+)"', instruction, re.I)
                    return f"[{content}]({markdown_target(match.group(1))})" if content and match else content
                if node.tag in {f"{M}oMath", f"{M}oMathPara"}:
                    formula = "".join(item.text or "" for item in node.iter(f"{M}t")).strip()
                    return f"`[公式：{formula or 'Word 公式'}]`"
                if node.tag == f"{W}del":
                    return ""
                return "".join(render_inline(child) for child in node)

            def paragraph_text(paragraph: ET.Element) -> str:
                return "".join(
                    render_inline(child) for child in paragraph if child.tag != f"{W}pPr"
                ).strip()

            def list_properties(props: ET.Element | None, style_id: str) -> tuple[str, int] | None:
                num_id = ""
                ilvl = 0
                num_pr = props.find(f"{W}numPr") if props is not None else None
                if num_pr is not None:
                    num_id_el = num_pr.find(f"{W}numId")
                    ilvl_el = num_pr.find(f"{W}ilvl")
                    num_id = num_id_el.get(f"{W}val") if num_id_el is not None else ""
                    try:
                        ilvl = int(ilvl_el.get(f"{W}val") or "0") if ilvl_el is not None else 0
                    except ValueError:
                        ilvl = 0
                elif style_id in style_lists:
                    num_id, ilvl = style_lists[style_id]
                if num_id and num_id != "0":
                    fmt = numbering_overrides.get((num_id, ilvl))
                    if not fmt:
                        fmt = abstract_levels.get(numberings.get(num_id, ""), {}).get(ilvl, "bullet")
                    marker = "- " if fmt.lower() in {"bullet", "none"} else "1. "
                    return marker, max(0, ilvl)
                if re.search(r"list|列表", style_id, re.I):
                    return "- ", 0
                return None

            lines: list[str] = []
            body = document.find(f"{W}body")
            if body is None:
                return ""
            for element in body:
                if element.tag == f"{W}tbl":
                    rows: list[list[str]] = []
                    for row in element.findall(f"{W}tr"):
                        cells: list[str] = []
                        for cell in row.findall(f"{W}tc"):
                            paragraphs = [
                                paragraph_text(paragraph) for paragraph in cell.findall(f"{W}p")
                            ]
                            cell_text = "<br>".join(part for part in paragraphs if part)
                            cells.append(cell_text.replace("|", "\\|") or " ")
                        rows.append(cells)
                    if rows:
                        lines.append("| " + " | ".join(rows[0]) + " |")
                        lines.append("|" + "---|" * len(rows[0]))
                        lines.extend("| " + " | ".join(row) + " |" for row in rows[1:])
                        lines.append("")
                    continue
                if element.tag != f"{W}p":
                    continue
                text = paragraph_text(element)
                if not text:
                    continue
                props = element.find(f"{W}pPr")
                style_el = props.find(f"{W}pStyle") if props is not None else None
                style_id = style_el.get(f"{W}val") if style_el is not None else ""
                level = headings.get(style_id or "")
                list_info = list_properties(props, style_id or "")
                if level:
                    lines.append("#" * level + " " + re.sub(r"^\*\*(.*)\*\*$", r"\1", text))
                elif list_info:
                    marker, ilvl = list_info
                    lines.append("    " * ilvl + marker + text)
                else:
                    lines.append(text)
                lines.append("")
            if used_footnotes or used_endnotes:
                lines.extend(("", "## 注释", ""))
                for note_id in dict.fromkeys(used_footnotes):
                    lines.append(f"[^fn{note_id}]: {footnotes[note_id]}")
                for note_id in dict.fromkeys(used_endnotes):
                    lines.append(f"[^en{note_id}]: {endnotes[note_id]}")
            if used_comments:
                lines.extend(("", "## Word 批注", ""))
                for note_id in dict.fromkeys(used_comments):
                    lines.append(f"- 批注{note_id}：{comments[note_id]}")
            return "\n".join(lines).strip()
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        raise RuntimeError(f"不是有效的 DOCX 文件：{exc}") from exc


def read_document(path_value: str, output_dir: str | None = None) -> str:
    path = Path(path_value)
    if not path.is_file():
        raise FileNotFoundError(f"找不到输入文件：{path}")
    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持 {extension} 文件。支持：{', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    if extension in {".md", ".markdown", ".txt"}:
        text = _read_text(path)
    elif extension in {".html", ".htm"}:
        text = _read_html(path)
    elif extension == ".pdf":
        text = _read_pdf(path)
    else:
        media_root = Path(output_dir) if output_dir else path.parent
        text = _read_docx(path, media_root / f"{path.stem}_images")
    if not text.strip():
        raise RuntimeError("输入文件没有可用正文。")
    return text.strip()


def convert_docx_to_markdown(
    path_value: str,
    output_path_value: str | None = None,
    media_dir_value: str | None = None,
) -> Path:
    """Convert a DOCX file to a Markdown file and return the saved path.

    Images are extracted beside the Markdown file by default, using a relative
    folder reference that can travel with the saved .md file.
    """

    path = Path(path_value)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 Word 文件：{path}")
    if path.suffix.lower() != ".docx":
        raise ValueError("Word 转 Markdown 仅支持 .docx 文件。")

    output_path = Path(output_path_value) if output_path_value else path.with_suffix(".md")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    media_dir = Path(media_dir_value) if media_dir_value else output_path.parent / f"{output_path.stem}_images"
    text = _read_docx(path, media_dir).strip()
    if not text:
        raise RuntimeError("Word 文件没有可转换的正文。")
    output_path.write_text(text + "\n", encoding="utf-8")
    return output_path

