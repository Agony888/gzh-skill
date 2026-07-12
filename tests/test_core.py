from __future__ import annotations

import os
import shutil
import threading
import time
import unittest
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from gzh_app.api_client import (
    PROTOCOL_DEEPSEEK,
    PROTOCOL_OPENAI_CHAT,
    PROTOCOL_OPENAI_COMPAT,
    PROTOCOL_OPENAI_RESPONSES,
    ApiConfig,
    ApiRequestCancelled,
    ModelResponse,
    TokenUsage,
    generate_text,
    generate_with_usage,
    validate_api_address,
)
from gzh_app.documents import convert_docx_to_markdown, read_document
from gzh_app.friendly_errors import describe_error
from gzh_app.generator import GenerationCancelled, extract_section_html, generate_article, generate_multi_theme
from gzh_app.markdown_preview import inline_segments, parse_markdown_preview
from gzh_app.preview_tools import render_markdown_document, write_theme_gallery
from gzh_app.markdown_tools import numbered_markdown_lines, prefix_markdown_lines, wrap_markdown_text
from gzh_app.profiles import ModelProfile, delete_profile, load_profiles, upsert_profile
from gzh_app.resources import (
    build_skill_context,
    estimate_request_tokens,
    export_custom_theme,
    import_custom_theme,
    inspect_theme_source,
    remove_custom_theme,
    select_theme,
    theme_specs,
)


@contextmanager
def workspace_tempdir():
    root = Path.cwd() / ".test-tmp"
    root.mkdir(exist_ok=True)
    path = root / f"case-{uuid.uuid4().hex}"
    path.mkdir()
    try:
        yield str(path)
    finally:
        shutil.rmtree(path, ignore_errors=True)


def make_minimal_docx(path: Path) -> None:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{w_ns}">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>主标题</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:rPr><w:b/></w:rPr><w:t>重点</w:t></w:r>
      <w:r><w:t>内容</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
      <w:r><w:t>列表项</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>
"""
    styles = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{w_ns}">
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
  </w:style>
</w:styles>
"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/styles.xml", styles)


def make_rich_docx(path: Path) -> None:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    document = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{w_ns}" xmlns:r="{r_ns}" xmlns:a="{a_ns}">
  <w:body>
    <w:p>
      <w:r><w:rPr><w:b/></w:rPr><w:t>粗体</w:t></w:r>
      <w:r><w:t xml:space="preserve"> </w:t></w:r>
      <w:r><w:rPr><w:i/></w:rPr><w:t>斜体</w:t></w:r>
      <w:r><w:t xml:space="preserve"> </w:t></w:r>
      <w:r><w:rPr><w:u w:val="single"/></w:rPr><w:t>下划线</w:t></w:r>
      <w:r><w:t xml:space="preserve"> </w:t></w:r>
      <w:r><w:rPr><w:strike/></w:rPr><w:t>删除线</w:t></w:r>
      <w:r><w:t xml:space="preserve"> </w:t></w:r>
      <w:hyperlink r:id="rIdHyper"><w:r><w:t>官网</w:t></w:r></w:hyperlink>
    </w:p>
    <w:p>
      <w:r><w:t>换行前</w:t><w:br/><w:t>换行后</w:t><w:tab/><w:t>制表后</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>图前</w:t><w:drawing><a:blip r:embed="rIdImage"/></w:drawing><w:t>图后</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
      <w:r><w:t>有序项</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="2"/></w:numPr></w:pPr>
      <w:r><w:t>嵌套无序项</w:t></w:r>
    </w:p>
  </w:body>
</w:document>
"""
    relationships = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdHyper" Type="{r_ns}/hyperlink" Target="https://example.com/a path(1)" TargetMode="External"/>
  <Relationship Id="rIdImage" Type="{r_ns}/image" Target="media/image one.png"/>
</Relationships>
"""
    numbering = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="{w_ns}">
  <w:abstractNum w:abstractNumId="10">
    <w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
  </w:abstractNum>
  <w:abstractNum w:abstractNumId="11">
    <w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl>
    <w:lvl w:ilvl="1"><w:numFmt w:val="bullet"/><w:lvlText w:val="◦"/></w:lvl>
  </w:abstractNum>
  <w:num w:numId="1"><w:abstractNumId w:val="10"/></w:num>
  <w:num w:numId="2"><w:abstractNumId w:val="11"/></w:num>
</w:numbering>
"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", relationships)
        archive.writestr("word/numbering.xml", numbering)
        archive.writestr("word/media/image one.png", b"not-a-real-png")


def make_notes_docx(path: Path) -> None:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="{w_ns}"><w:body>
  <w:p><w:r><w:t>正文</w:t><w:footnoteReference w:id="1"/><w:commentReference w:id="2"/></w:r></w:p>
  <w:p><w:fldSimple w:instr='HYPERLINK "https://example.com/field"'><w:r><w:t>字段链接</w:t></w:r></w:fldSimple></w:p>
  <w:p><w:r><w:t>分页前</w:t><w:br w:type="page"/><w:t>分页后</w:t></w:r></w:p>
</w:body></w:document>"""
    footnotes = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:footnotes xmlns:w="{w_ns}"><w:footnote w:id="1"><w:p><w:r><w:t>脚注内容</w:t></w:r></w:p></w:footnote></w:footnotes>"""
    comments = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:comments xmlns:w="{w_ns}"><w:comment w:id="2"><w:p><w:r><w:t>批注内容</w:t></w:r></w:p></w:comment></w:comments>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/footnotes.xml", footnotes)
        archive.writestr("word/comments.xml", comments)


class CoreTests(unittest.TestCase):
    def test_theme_selection(self):
        self.assertEqual(select_theme("一篇产品设计与科技评论"), "graphite-minimal")
        self.assertEqual(select_theme("普通教程和工具清单"), "moyu-green")

    def test_section_extraction(self):
        value = extract_section_html("说明\n```html\n<section><p>正文</p></section>\n```")
        self.assertEqual(value, "<section><p>正文</p></section>")

    def test_text_document(self):
        with workspace_tempdir() as directory:
            path = Path(directory) / "文章.txt"
            path.write_text("标题\n\n正文", encoding="utf-8")
            self.assertIn("正文", read_document(str(path)))

    def test_docx_to_markdown_file(self):
        with workspace_tempdir() as directory:
            source = Path(directory) / "文章.docx"
            target = Path(directory) / "文章.md"
            make_minimal_docx(source)
            result = convert_docx_to_markdown(str(source), str(target))
            text = result.read_text(encoding="utf-8")
            self.assertEqual(result, target)
            self.assertIn("# 主标题", text)
            self.assertIn("**重点**内容", text)
            self.assertIn("- 列表项", text)
            self.assertIn("| A | B |", text)
            self.assertFalse((Path(directory) / "文章_images").exists())

    def test_docx_rich_format_numbering_and_image_order(self):
        with workspace_tempdir() as directory:
            source = Path(directory) / "丰富文档.docx"
            target = Path(directory) / "输出文档.md"
            media_dir = Path(directory) / "输出 图片"
            make_rich_docx(source)
            result = convert_docx_to_markdown(str(source), str(target), str(media_dir))
            text = result.read_text(encoding="utf-8")
            self.assertIn("**粗体** *斜体* <u>下划线</u> ~~删除线~~", text)
            self.assertIn("[官网](https://example.com/a%20path%281%29)", text)
            self.assertIn("换行前  \n换行后\t制表后", text)
            image = "![](%E8%BE%93%E5%87%BA%20%E5%9B%BE%E7%89%87/01-image%20one.png)"
            self.assertIn(f"图前{image}图后", text)
            self.assertTrue((media_dir / "01-image one.png").is_file())
            self.assertIn("1. 有序项", text)
            self.assertIn("    - 嵌套无序项", text)

    def test_docx_archive_is_closed_after_conversion(self):
        opened: list[zipfile.ZipFile] = []

        class TrackingZipFile(zipfile.ZipFile):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                opened.append(self)

        with workspace_tempdir() as directory:
            source = Path(directory) / "关闭检查.docx"
            make_minimal_docx(source)
            with patch("gzh_app.documents.zipfile.ZipFile", TrackingZipFile):
                convert_docx_to_markdown(str(source))
            self.assertEqual(len(opened), 1)
            self.assertIsNone(opened[0].fp)

    def test_docx_footnotes_comments_fields_and_page_breaks(self):
        with workspace_tempdir() as directory:
            source = Path(directory) / "注释文档.docx"
            make_notes_docx(source)
            text = read_document(str(source))
            self.assertIn("正文[^fn1]〔批注2〕", text)
            self.assertIn("[字段链接](https://example.com/field)", text)
            self.assertIn("分页前\n\n---\n\n分页后", text)
            self.assertIn("[^fn1]: 脚注内容", text)
            self.assertIn("- 批注2：批注内容", text)

    def test_markdown_toolbar_helpers(self):
        self.assertEqual(wrap_markdown_text("重点", "**", "**"), "**重点**")
        self.assertEqual(prefix_markdown_lines("第一行\n第二行", "> "), "> 第一行\n> 第二行")
        self.assertEqual(numbered_markdown_lines("甲\n乙"), "1. 甲\n2. 乙")
        self.assertEqual(prefix_markdown_lines("甲\n\n乙", "- "), "- 甲\n\n- 乙")
        self.assertEqual(numbered_markdown_lines("甲\n\n乙"), "1. 甲\n\n2. 乙")

    def test_markdown_live_preview_parser(self):
        blocks = parse_markdown_preview("# 标题\n\n> 引用\n\n- 项目\n\n```python\nprint(1)\n```")
        self.assertEqual(blocks[0].kind, "h1")
        self.assertTrue(any(block.kind == "quote" for block in blocks))
        self.assertTrue(any(block.kind == "bullet" for block in blocks))
        self.assertTrue(any(block.kind == "code" and block.meta == "python" for block in blocks))
        segments = inline_segments("**重点**和[链接](https://example.com)")
        self.assertIn(("重点", "bold"), segments)
        self.assertIn(("链接", "link"), segments)

    def test_markdown_preview_frontmatter_tasks_and_browser_html(self):
        source = "---\ntitle: 示例\n---\n\n- [x] 完成\n\n| A | B |\n|---|---|\n| 1 | 2 |"
        blocks = parse_markdown_preview(source)
        self.assertEqual(blocks[0].kind, "frontmatter")
        self.assertTrue(any(block.kind == "task" and block.meta.endswith("checked") for block in blocks))
        rendered = render_markdown_document(source, auto_refresh=False)
        self.assertIn("<table>", rendered)
        self.assertIn("文档元数据", rendered)
        self.assertIn("☑ 完成", rendered)
        self.assertNotIn("http-equiv=\"refresh\"", rendered)

    def test_https_is_required_for_remote_api_keys(self):
        with self.assertRaisesRegex(RuntimeError, "HTTPS"):
            validate_api_address("http://example.com/v1", "secret")
        self.assertEqual(
            validate_api_address("http://localhost:11434/v1", "secret"),
            "http://localhost:11434/v1",
        )

    def test_inflight_api_request_can_be_cancelled(self):
        class SlowHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                time.sleep(3)
                body = b'{"choices":[{"message":{"content":"OK"}}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
        server.daemon_threads = True
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        event = threading.Event()
        outcome: list[BaseException] = []
        config = ApiConfig(
            PROTOCOL_OPENAI_COMPAT,
            f"http://127.0.0.1:{server.server_port}/v1",
            "",
            "local-model",
            timeout=20,
        )

        def request():
            try:
                generate_with_usage(config, "system", "user", event)
            except BaseException as exc:
                outcome.append(exc)

        worker = threading.Thread(target=request, daemon=True)
        started = time.monotonic()
        worker.start()
        time.sleep(0.2)
        event.set()
        worker.join(2)
        elapsed = time.monotonic() - started
        server.shutdown()
        server.server_close()
        self.assertFalse(worker.is_alive())
        self.assertLess(elapsed, 2)
        self.assertTrue(outcome and isinstance(outcome[0], ApiRequestCancelled), outcome)

    def test_friendly_error_replies(self):
        auth = describe_error(RuntimeError("API 返回 HTTP 401：invalid API key"))
        self.assertIn("API Key", auth.title)
        rate = describe_error(RuntimeError("HTTP 429 rate limit"))
        self.assertIn("频繁", rate.title)
        file_error = describe_error(PermissionError("permission denied"))
        self.assertIn("文件", file_error.title)

    def test_model_profile_roundtrip_without_key(self):
        with workspace_tempdir() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            profile = ModelProfile(
                "测试方案",
                PROTOCOL_OPENAI_CHAT,
                "https://example.test/v1",
                "custom-model",
                "high",
                max_output_tokens=4096,
            )
            upsert_profile(profile)
            loaded = next(item for item in load_profiles() if item.name == "测试方案")
            self.assertEqual(loaded.model, "custom-model")
            self.assertNotIn("api_key", loaded.__dataclass_fields__)
            remaining = delete_profile("测试方案")
            self.assertFalse(any(item.name == "测试方案" for item in remaining))

    def test_custom_theme_import_export_and_remove(self):
        theme_text = """# 测试主题
## 设计变量
主色：#123456
## 文章类型 → 组件组合配方
教程
## 完整文章模板
```html
<section><p><span leaf="">正文。</span></p></section>
```
## Markdown → 组件映射
标题映射
"""
        with workspace_tempdir() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            source = Path(directory) / "theme-test-custom.md"
            exported = Path(directory) / "exported.md"
            source.write_text(theme_text, encoding="utf-8")
            spec = import_custom_theme(str(source), name="测试主题", theme_id="test-custom")
            self.assertFalse(spec.built_in)
            self.assertIn("test-custom", theme_specs(include_auto=False))
            self.assertIn("测试主题", build_skill_context("test-custom"))
            gallery = write_theme_gallery(spec)
            self.assertTrue(gallery.is_file())
            self.assertIn("测试主题", gallery.read_text(encoding="utf-8"))
            export_custom_theme("test-custom", str(exported))
            self.assertEqual(exported.read_text(encoding="utf-8"), theme_text)
            remove_custom_theme("test-custom")
            self.assertNotIn("test-custom", theme_specs(include_auto=False))

    def test_custom_theme_component_lint_blocks_forbidden_html(self):
        theme_text = """# 坏主题
## 设计变量
主色
## 文章类型
教程
## 完整文章模板
```html
<div><span leaf="">正文。</span></div>
```
## Markdown 映射
标题
<section><span leaf="">标记。</span></section>
"""
        with workspace_tempdir() as directory:
            source = Path(directory) / "theme-bad.md"
            source.write_text(theme_text, encoding="utf-8")
            validation = inspect_theme_source(str(source))
            self.assertTrue(any("<div>" in error for error in validation.errors))

    def test_skill_context(self):
        context = build_skill_context("moyu-green")
        self.assertIn("摸鱼绿", context)
        self.assertIn("span leaf", context)
        self.assertLess(
            estimate_request_tokens("# 文章", "moyu-green", "compact"),
            estimate_request_tokens("# 文章", "moyu-green", "full"),
        )

    @patch("gzh_app.generator.generate_with_usage")
    def test_end_to_end_generation(self, model):
        model.return_value = ModelResponse(
            '<section><p><span leaf="">测试正文。</span></p></section>',
            TokenUsage(120, 40, 160),
        )
        with workspace_tempdir() as directory:
            source = Path(directory) / "测试文章.md"
            source.write_text("# 测试文章\n\n测试正文。", encoding="utf-8")
            config = ApiConfig(PROTOCOL_OPENAI_RESPONSES, "https://example.test/v1", "key", "model")
            result = generate_article(
                str(source), directory, "moyu-green", config, auto_repair=True
            )
            self.assertTrue(result.content_path.exists())
            self.assertTrue(result.preview_path.exists())
            self.assertEqual(result.errors, [])
            self.assertEqual(result.warnings, [])
            self.assertEqual(result.usage.total_tokens, 160)
            self.assertEqual(result.request_count, 1)

    @patch("gzh_app.generator.generate_with_usage")
    def test_editor_generation_without_source_file(self, model):
        model.return_value = ModelResponse('<section><p><span leaf="">编辑器正文。</span></p></section>')
        with workspace_tempdir() as directory:
            config = ApiConfig(PROTOCOL_OPENAI_RESPONSES, "https://example.test/v1", "key", "model")
            result = generate_article(
                None,
                directory,
                "moyu-green",
                config,
                article_override="# 编辑器文章\n\n编辑器正文。",
                source_name="编辑器文章.md",
            )
            self.assertTrue(result.preview_path.exists())

    @patch("gzh_app.generator._load_validator")
    @patch("gzh_app.generator.generate_with_usage")
    def test_residual_warnings_block_release_output(self, model, load_validator):
        model.return_value = ModelResponse('<section><p><span leaf="">正文。</span></p></section>')
        load_validator.return_value = lambda *_: ([], ["残留警告"], 1)
        with workspace_tempdir() as directory:
            config = ApiConfig(PROTOCOL_OPENAI_RESPONSES, "https://example.test/v1", "key", "model")
            with self.assertRaisesRegex(RuntimeError, "严格发布标准"):
                generate_article(
                    None,
                    directory,
                    "moyu-green",
                    config,
                    article_override="# 正文",
                    source_name="警告测试.md",
                )
            self.assertFalse(list(Path(directory).glob("*.html")))

    @patch("gzh_app.generator.generate_with_usage")
    def test_multi_theme_generation_and_comparison_page(self, model):
        model.return_value = ModelResponse('<section><p><span leaf="">多主题正文。</span></p></section>')
        with workspace_tempdir() as directory:
            config = ApiConfig(PROTOCOL_OPENAI_RESPONSES, "https://example.test/v1", "key", "model")
            result = generate_multi_theme(
                None,
                directory,
                ["moyu-green", "graphite-minimal"],
                config,
                article_override="# 多主题\n\n正文。",
                source_name="多主题.md",
            )
            self.assertEqual(len(result.results), 2)
            self.assertTrue(result.comparison_path.exists())
            comparison = result.comparison_path.read_text(encoding="utf-8")
            self.assertIn("moyu-green", comparison)
            self.assertIn("graphite-minimal", comparison)

    def test_cancel_before_generation(self):
        event = threading.Event()
        event.set()
        with workspace_tempdir() as directory:
            config = ApiConfig(PROTOCOL_OPENAI_RESPONSES, "https://example.test/v1", "key", "model")
            with self.assertRaises(GenerationCancelled):
                generate_article(
                    None,
                    directory,
                    "moyu-green",
                    config,
                    article_override="# 正文",
                    cancel_event=event,
                )

    @patch("gzh_app.api_client._post_json")
    def test_responses_reasoning(self, post):
        post.return_value = {"output_text": "OK"}
        config = ApiConfig(
            PROTOCOL_OPENAI_RESPONSES,
            "https://api.openai.com/v1",
            "key",
            "custom-model",
            "high",
        )
        self.assertEqual(generate_text(config, "system", "user"), "OK")
        payload = post.call_args.args[2]
        self.assertEqual(payload["reasoning"], {"effort": "high"})

    @patch("gzh_app.api_client._post_json")
    def test_openai_chat_reasoning(self, post):
        post.return_value = {"choices": [{"message": {"content": "OK"}}]}
        config = ApiConfig(
            PROTOCOL_OPENAI_CHAT,
            "https://example.test/v1",
            "key",
            "custom-model",
            "low",
        )
        self.assertEqual(generate_text(config, "system", "user"), "OK")
        payload = post.call_args.args[2]
        self.assertEqual(payload["reasoning_effort"], "low")
        self.assertIn("max_completion_tokens", payload)
        self.assertNotIn("max_tokens", payload)

    @patch("gzh_app.api_client._post_json")
    def test_deepseek_protocol(self, post):
        post.return_value = {"choices": [{"message": {"content": "OK"}}]}
        config = ApiConfig(
            PROTOCOL_DEEPSEEK,
            "https://api.deepseek.com",
            "key",
            "deepseek-v4-flash",
            "high",
        )
        self.assertEqual(generate_text(config, "system", "user"), "OK")
        url, _, payload, _ = post.call_args.args
        self.assertEqual(url, "https://api.deepseek.com/chat/completions")
        self.assertNotIn("reasoning_effort", payload)

    @patch("gzh_app.api_client._post_json")
    def test_deepseek_thinking_mode(self, post):
        post.return_value = {"choices": [{"message": {"content": "OK"}}]}
        config = ApiConfig(
            protocol=PROTOCOL_DEEPSEEK,
            base_url="https://api.deepseek.com",
            api_key="key",
            model="deepseek-v4-pro",
            reasoning_effort="max",
            deepseek_thinking="enabled",
            max_output_tokens=8192,
        )
        self.assertEqual(generate_text(config, "system", "user"), "OK")
        payload = post.call_args.args[2]
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["reasoning_effort"], "max")
        self.assertEqual(payload["max_tokens"], 8192)

    @patch("gzh_app.api_client._post_json")
    def test_generic_compat_without_key(self, post):
        post.return_value = {"choices": [{"message": {"content": "OK"}}]}
        config = ApiConfig(PROTOCOL_OPENAI_COMPAT, "http://localhost:11434/v1", "", "local-model")
        self.assertEqual(generate_text(config, "system", "user"), "OK")
        payload = post.call_args.args[2]
        self.assertIn("max_tokens", payload)


if __name__ == "__main__":
    unittest.main()

