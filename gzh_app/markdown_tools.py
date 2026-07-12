from __future__ import annotations


def wrap_markdown_text(
    text: str,
    before: str,
    after: str | None = None,
    placeholder: str = "文字",
) -> str:
    """Wrap selected Markdown text, using a placeholder when nothing is selected."""

    value = text if text else placeholder
    return f"{before}{value}{after if after is not None else before}"


def prefix_markdown_lines(text: str, prefix: str, placeholder: str = "内容") -> str:
    """Prefix every line in a Markdown selection."""

    value = text if text else placeholder
    lines = value.splitlines() or [placeholder]
    return "\n".join(f"{prefix}{line}" if line.strip() else "" for line in lines)


def numbered_markdown_lines(text: str, placeholder: str = "条目") -> str:
    """Turn selected lines into a Markdown ordered list."""

    value = text if text else placeholder
    lines = value.splitlines() or [placeholder]
    output: list[str] = []
    number = 1
    for line in lines:
        if not line.strip():
            output.append("")
            continue
        output.append(f"{number}. {line.lstrip()}")
        number += 1
    return "\n".join(output)

