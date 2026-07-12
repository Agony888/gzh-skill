from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MarkdownBlock:
    kind: str
    text: str = ""
    meta: str = ""


INLINE_PATTERN = re.compile(
    r"(!\[([^]]*)\]\(([^)]+)\))"
    r"|(\[([^]]+)\]\(([^)]+)\))"
    r"|(\*\*(.+?)\*\*)"
    r"|(~~(.+?)~~)"
    r"|(==(.+?)==)"
    r"|(<u>(.+?)</u>)"
    r"|(`([^`]+)`)",
    re.I,
)


def inline_segments(text: str) -> list[tuple[str, str]]:
    """Return display text and semantic tag pairs for a Markdown inline string."""

    output: list[tuple[str, str]] = []
    position = 0
    for match in INLINE_PATTERN.finditer(text):
        if match.start() > position:
            output.append((text[position : match.start()], "normal"))
        value = match.group(0)
        if value.startswith("!["):
            output.append((f"🖼 {match.group(2) or '图片'}", "image"))
        elif value.startswith("["):
            output.append((match.group(5), "link"))
        elif value.startswith("**"):
            output.append((match.group(8), "bold"))
        elif value.startswith("~~"):
            output.append((match.group(10), "strike"))
        elif value.startswith("=="):
            output.append((match.group(12), "highlight"))
        elif value.lower().startswith("<u>"):
            output.append((match.group(14), "underline"))
        else:
            code = match.group(16) or value.strip("` ")
            output.append((code, "code"))
        position = match.end()
    if position < len(text):
        output.append((text[position:], "normal"))
    return output or [(text, "normal")]


def parse_markdown_preview(text: str) -> list[MarkdownBlock]:
    """Parse common Markdown blocks for the in-app live preview."""

    blocks: list[MarkdownBlock] = []
    lines = text.splitlines()
    index = 0
    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            if lines[end].strip() == "---":
                metadata = "\n".join(lines[1:end]).strip()
                if metadata:
                    blocks.append(MarkdownBlock("frontmatter", metadata))
                index = end + 1
                break
    in_code = False
    code_language = ""
    code_lines: list[str] = []
    quote_lines: list[str] = []

    def flush_quote() -> None:
        if quote_lines:
            blocks.append(MarkdownBlock("quote", "\n".join(quote_lines)))
            quote_lines.clear()

    for line in lines[index:]:
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_code:
                blocks.append(MarkdownBlock("code", "\n".join(code_lines), code_language))
                code_lines = []
                code_language = ""
                in_code = False
            else:
                in_code = True
                code_language = stripped[3:].strip()
            continue
        if in_code:
            code_lines.append(line)
            continue
        if stripped.startswith(">"):
            quote_lines.append(re.sub(r"^\s*>\s?", "", line))
            continue
        flush_quote()
        if not stripped:
            blocks.append(MarkdownBlock("blank"))
        elif re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", stripped):
            blocks.append(MarkdownBlock("rule"))
        elif match := re.match(r"^(#{1,6})\s+(.+)$", stripped):
            blocks.append(MarkdownBlock(f"h{len(match.group(1))}", match.group(2)))
        elif match := re.match(r"^(\s*)[-+*]\s+\[([ xX])\]\s+(.+)$", line):
            indent = len(match.group(1).replace("\t", "    ")) // 2
            checked = "checked" if match.group(2).lower() == "x" else "open"
            blocks.append(MarkdownBlock("task", match.group(3), f"{indent}:{checked}"))
        elif match := re.match(r"^\s*[-+*]\s+(.+)$", line):
            indent = (len(line) - len(line.lstrip(" \t"))) // 2
            blocks.append(MarkdownBlock("bullet", match.group(1), str(indent)))
        elif match := re.match(r"^(\s*)(\d+)[.)]\s+(.+)$", line):
            indent = len(match.group(1).replace("\t", "    ")) // 2
            blocks.append(MarkdownBlock("number", match.group(3), f"{indent}:{match.group(2)}"))
        elif match := re.fullmatch(r"!\[([^]]*)\]\(([^)]+)\)", stripped):
            blocks.append(MarkdownBlock("image", match.group(1) or "图片", match.group(2)))
        elif stripped.startswith("|") and stripped.endswith("|"):
            if not re.fullmatch(r"\|?[\s:|-]+\|?", stripped):
                blocks.append(MarkdownBlock("table", stripped.strip("| ")))
        else:
            blocks.append(MarkdownBlock("paragraph", line))
    if in_code:
        blocks.append(MarkdownBlock("code", "\n".join(code_lines), code_language))
    flush_quote()
    return blocks

