from __future__ import annotations

import html
import re
from pathlib import Path

import markdown

from .resources import ThemeSpec, inspect_theme_source, settings_dir


PREVIEW_CSS = """
*{box-sizing:border-box}body{margin:0;background:#eef3f0;color:#24342e;font-family:"Microsoft YaHei UI",sans-serif}
.shell{max-width:860px;margin:0 auto;padding:28px 18px 60px}.bar{position:sticky;top:0;z-index:2;padding:12px 16px;background:#0b6e4f;color:#fff;border-radius:12px;margin-bottom:18px;box-shadow:0 8px 24px rgba(11,110,79,.18)}
.article{background:#fff;padding:34px 42px;border-radius:14px;box-shadow:0 10px 30px rgba(25,55,44,.08);line-height:1.85;overflow-wrap:anywhere}.metadata{padding:12px 15px;background:#f2f5f4;border-radius:8px;color:#5d6b65}.metadata pre{margin:6px 0 0;padding:0;background:transparent;color:inherit}
h1,h2,h3,h4{color:#123d2f;line-height:1.35;margin-top:1.5em}h1{font-size:30px;margin-top:0}h2{border-left:5px solid #0b6e4f;padding-left:12px}blockquote{margin:18px 0;padding:12px 18px;background:#edf6f1;border-left:4px solid #51a383;color:#315c4c}
pre{overflow:auto;padding:16px;border-radius:10px;background:#17251f;color:#eff8f4;line-height:1.6}code{font-family:Consolas,monospace}p code,li code{padding:2px 5px;border-radius:4px;background:#edf0ef;color:#9b2c65}
table{width:100%;border-collapse:collapse;margin:18px 0}th,td{border:1px solid #cedbd5;padding:9px 11px;text-align:left}th{background:#eaf4ef}img{display:block;max-width:100%;height:auto;margin:16px auto;border-radius:8px}a{color:#0b6e4f}hr{border:0;border-top:1px solid #d8e2dd;margin:28px 0}.footnote{font-size:13px;color:#607068}
@media(max-width:700px){.shell{padding:10px}.article{padding:24px 18px}}
"""


def _safe_markdown_source(text: str) -> str:
    placeholders = {
        "<u>": "GZHSAFEUNDERLINEOPEN",
        "</u>": "GZHSAFEUNDERLINECLOSE",
        "<br>": "GZHSAFEBREAK",
        "<br/>": "GZHSAFEBREAK",
        "<br />": "GZHSAFEBREAK",
    }
    value = text
    for tag, marker in placeholders.items():
        value = value.replace(tag, marker)
    # Escape raw HTML without escaping Markdown's leading blockquote marker `>`.
    value = value.replace("&", "&amp;").replace("<", "&lt;")
    value = value.replace("GZHSAFEUNDERLINEOPEN", "<u>")
    value = value.replace("GZHSAFEUNDERLINECLOSE", "</u>")
    value = value.replace("GZHSAFEBREAK", "<br>")
    return value


def _strip_dangerous_urls(rendered: str) -> str:
    return re.sub(
        r'(?i)\s(href|src)=["\']\s*(?:javascript|vbscript):[^"\']*["\']',
        "",
        rendered,
    )


def render_markdown_document(
    text: str,
    title: str = "Markdown 完整预览",
    base_dir: Path | None = None,
    auto_refresh: bool = True,
) -> str:
    metadata = ""
    source = text
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                raw_metadata = "\n".join(lines[1:index]).strip()
                if raw_metadata:
                    metadata = (
                        '<section class="metadata"><strong>文档元数据</strong><pre>'
                        + html.escape(raw_metadata)
                        + "</pre></section>"
                    )
                source = "\n".join(lines[index + 1 :])
                break
    source = re.sub(
        r"(?m)^(\s*[-+*]\s+)\[([ xX])\]\s+",
        lambda match: match.group(1) + ("☑ " if match.group(2).lower() == "x" else "☐ "),
        source,
    )
    rendered = markdown.markdown(
        _safe_markdown_source(source),
        extensions=["extra", "sane_lists", "nl2br"],
        output_format="html5",
    )
    rendered = _strip_dangerous_urls(rendered)
    base = ""
    if base_dir is not None:
        base = f'<base href="{html.escape(base_dir.resolve().as_uri() + "/", quote=True)}">'
    refresh = '<meta http-equiv="refresh" content="1">' if auto_refresh else ""
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{refresh}{base}
<title>{html.escape(title)}</title><style>{PREVIEW_CSS}</style></head><body>
<main class="shell"><div class="bar">Markdown 完整预览 · 页面每秒自动刷新</div>
<article class="article">{metadata}{rendered}</article></main></body></html>"""


def write_markdown_preview(text: str, title: str, base_dir: Path | None = None) -> Path:
    destination = settings_dir() / "previews" / "markdown-live-preview.html"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(render_markdown_document(text, title, base_dir), encoding="utf-8")
    temporary.replace(destination)
    return destination


def _theme_blocks(text: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    heading = "主题组件"
    position = 0
    pattern = re.compile(r"```html\s*\n(.*?)```", re.I | re.S)
    for match in pattern.finditer(text):
        before = text[position : match.start()]
        headings = re.findall(r"^#{2,4}\s+(.+)$", before, re.M)
        if headings:
            heading = headings[-1].strip()
        blocks.append((heading, match.group(1).strip()))
        position = match.end()
    return blocks


def write_theme_gallery(spec: ThemeSpec) -> Path:
    if spec.path is None:
        raise ValueError("该主题没有组件库文件。")
    validation = inspect_theme_source(str(spec.path))
    if validation.errors:
        raise ValueError("主题组件库校验未通过：\n" + "\n".join(validation.errors))
    blocks = _theme_blocks(spec.path.read_text(encoding="utf-8"))
    cards = []
    for index, (title, component) in enumerate(blocks, start=1):
        cards.append(
            f'<section class="component"><h2>{index:02d} · {html.escape(title)}</h2>'
            f'<div class="canvas">{component}</div></section>'
        )
    destination = settings_dir() / "previews" / f"theme-{spec.theme_id}-gallery.html"
    destination.parent.mkdir(parents=True, exist_ok=True)
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(spec.name)} · 组件预览</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#eef2f0;color:#26352f;font-family:"Microsoft YaHei UI",sans-serif}}header{{padding:24px 5vw;background:#103e31;color:white}}header h1{{margin:0 0 5px}}main{{max-width:900px;margin:auto;padding:22px}}.component{{margin:0 0 18px;padding:18px;background:white;border:1px solid #d6e0db;border-radius:14px;box-shadow:0 8px 22px rgba(20,60,45,.06)}}.component>h2{{margin:0 0 14px;font-size:16px;color:#0b6e4f}}.canvas{{max-width:677px;margin:auto;overflow:hidden}}</style></head>
<body><header><h1>{html.escape(spec.name)}</h1><div>{html.escape(spec.theme_id)} · {len(blocks)} 个 HTML 组件</div></header><main>{''.join(cards)}</main></body></html>"""
    destination.write_text(page, encoding="utf-8")
    return destination

