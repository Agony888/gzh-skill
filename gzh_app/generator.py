from __future__ import annotations

import html
import importlib.util
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from .api_client import (
    ApiConfig,
    ApiRequestCancelled,
    TokenUsage,
    generate_with_usage,
)
from .documents import read_document
from .resources import build_skill_context, preview_template, select_theme, skill_root, theme_display
from .resources import estimate_tokens


Progress = Callable[[str], None]


@dataclass(slots=True)
class GenerationResult:
    content_path: Path
    preview_path: Path
    theme_id: str
    errors: list[str]
    warnings: list[str]
    repair_rounds: int
    usage: TokenUsage = TokenUsage()
    request_count: int = 0


@dataclass(slots=True)
class MultiThemeResult:
    results: list[GenerationResult]
    comparison_path: Path

    @property
    def usage(self) -> TokenUsage:
        total = TokenUsage()
        for result in self.results:
            total += result.usage
        return total

    @property
    def request_count(self) -> int:
        return sum(result.request_count for result in self.results)


class GenerationCancelled(RuntimeError):
    pass


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("任务已取消。")


@lru_cache(maxsize=1)
def _load_validator():
    validator_path = skill_root() / "scripts" / "validate_gzh_html.py"
    spec = importlib.util.spec_from_file_location("gzh_design_validator", validator_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载公众号 HTML 校验器：{validator_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate


def extract_section_html(model_output: str) -> str:
    text = model_output.strip()
    text = re.sub(r"^```(?:html)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("<section")
    end = text.rfind("</section>")
    if start < 0 or end < 0:
        raise RuntimeError("模型没有返回完整的 <section>…</section> 正文。")
    return text[start : end + len("</section>")].strip()


def _safe_stem(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return value[:100] or "公众号文章"


def _system_prompt(skill_context: str) -> str:
    return f"""你是微信公众号 HTML 排版引擎。严格执行下面的 gzh-design-skill 和组件库。

硬性要求：
1. 只能输出一个从 <section> 开始、到 </section> 结束的纯正文 HTML 片段。
2. 禁止输出 Markdown 代码围栏、解释、DOCTYPE、html、head、body。
3. 不得删减、杜撰或改写原文的实质信息；保留全部段落、图片和表格信息。
4. 只使用当前指定主题和通用组件库中的 HTML 结构，不跨主题混用。
5. 所有样式内联，严格遵守微信公众号平台红线和 span leaf 包裹要求。
6. 中文正文使用全角标点；代码、URL 和英文专名内部保持原样。

{skill_context}
"""


def _generation_prompt(article: str, author: str, theme_id: str) -> str:
    author_instruction = (
        f"作者署名使用：{author}" if author.strip() else "作者未提供，保留 skill 规定的作者占位符。"
    )
    return f"""请把下面文章完整转换为微信公众号正文 HTML。

当前主题：{theme_display(theme_id)}（{theme_id}）
{author_instruction}
请直接输出最终 <section> HTML，不要解释。

--- 原文开始 ---
{article}
--- 原文结束 ---
"""


def _repair_prompt(html: str, errors: list[str], warnings: list[str], theme_id: str) -> str:
    issues = "\n".join(f"- {item}" for item in errors + warnings)
    return f"""下面是一次公众号 HTML 校验未完全通过的结果。请根据当前主题组件库修复全部问题，
保持文章内容、主题与顺序不变，只返回修复后的完整 <section> HTML。

当前主题：{theme_display(theme_id)}（{theme_id}）
校验问题：
{issues}

--- 待修复 HTML 开始 ---
{html}
--- 待修复 HTML 结束 ---
"""


def generate_article(
    input_path: str | None,
    output_dir: str,
    requested_theme: str,
    api_config: ApiConfig,
    author: str = "",
    auto_repair: bool = True,
    max_repairs: int = 2,
    article_override: str | None = None,
    source_name: str | None = None,
    prompt_mode: str = "compact",
    cancel_event: threading.Event | None = None,
    progress: Progress | None = None,
) -> GenerationResult:
    log = progress or (lambda _: None)
    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)

    _check_cancel(cancel_event)
    if article_override is None:
        if not input_path:
            raise ValueError("没有输入文件或编辑器正文。")
        log("正在读取输入文档……")
        article = read_document(input_path, str(destination))
    else:
        article = article_override.strip()
        if not article:
            raise ValueError("Markdown 编辑器正文为空。")
    theme_id = select_theme(article) if requested_theme == "auto" else requested_theme
    log(f"使用主题：{theme_display(theme_id)}（{theme_id}）")
    log("正在加载 skill 与主题组件库……")
    context = build_skill_context(theme_id, prompt_mode)
    system = _system_prompt(context)
    log(f"预计输入约 {estimate_tokens(system + article):,} tokens（仅估算）。")

    _check_cancel(cancel_event)
    log(f"正在请求模型：{api_config.model}……")
    usage = TokenUsage()
    request_count = 0
    try:
        response = generate_with_usage(
            api_config,
            system,
            _generation_prompt(article, author, theme_id),
            cancel_event=cancel_event,
        )
    except ApiRequestCancelled as exc:
        raise GenerationCancelled(str(exc)) from exc
    raw = response.text
    usage += response.usage
    request_count += 1
    _check_cancel(cancel_event)
    html = extract_section_html(raw)

    validate = _load_validator()
    repair_rounds = 0
    errors, warnings, leaf_count = validate(html, "<model-output>")
    log(f"首次校验：{len(errors)} 个错误，{len(warnings)} 个警告，{leaf_count} 个 leaf 节点。")
    while auto_repair and (errors or warnings) and repair_rounds < max_repairs:
        _check_cancel(cancel_event)
        repair_rounds += 1
        log(f"正在进行第 {repair_rounds} 轮自动修复……")
        try:
            repaired = generate_with_usage(
                api_config,
                system,
                _repair_prompt(html, errors, warnings, theme_id),
                cancel_event=cancel_event,
            )
        except ApiRequestCancelled as exc:
            raise GenerationCancelled(str(exc)) from exc
        usage += repaired.usage
        request_count += 1
        html = extract_section_html(repaired.text)
        _check_cancel(cancel_event)
        errors, warnings, leaf_count = validate(html, "<repaired-output>")
        log(f"修复后校验：{len(errors)} 个错误，{len(warnings)} 个警告。")

    if errors or warnings:
        detail = "\n".join(f"• {item}" for item in errors + warnings)
        kind = "错误或警告" if errors and warnings else ("致命错误" if errors else "警告")
        raise RuntimeError(f"HTML 仍有校验{kind}，按严格发布标准未输出成品：\n{detail}")

    source = Path(source_name or input_path or "未命名.md")
    base = _safe_stem(source.stem)
    theme_name = theme_display(theme_id)
    content_path = destination / f"{base}_排版_{theme_name}({theme_id}).html"
    preview_path = destination / f"{base}_排版_{theme_name}({theme_id})_预览.html"
    content_path.write_text(html + "\n", encoding="utf-8")
    preview = preview_template().replace("{{TITLE}}", content_path.stem).replace(
        "<!--GZH_CONTENT-->", html
    )
    preview_path.write_text(preview, encoding="utf-8")
    log(f"已生成：{content_path.name}")
    log(f"已生成预览：{preview_path.name}")
    if usage.total_tokens:
        log(
            f"模型用量：输入 {usage.input_tokens:,}、输出 {usage.output_tokens:,}、"
            f"合计 {usage.total_tokens:,} tokens；请求 {request_count} 次。"
        )
    return GenerationResult(
        content_path=content_path,
        preview_path=preview_path,
        theme_id=theme_id,
        errors=errors,
        warnings=warnings,
        repair_rounds=repair_rounds,
        usage=usage,
        request_count=request_count,
    )


def _write_comparison_page(
    results: list[GenerationResult], destination: Path, source_name: str
) -> Path:
    base = _safe_stem(Path(source_name).stem)
    comparison_path = destination / f"{base}_多主题对比.html"
    cards = []
    for result in results:
        theme_name = theme_display(result.theme_id)
        preview_name = result.preview_path.name
        cards.append(
            f"""<article class="card">
  <header><strong>{html.escape(theme_name)}</strong><code>{html.escape(result.theme_id)}</code></header>
  <iframe src="{html.escape(preview_name, quote=True)}" title="{html.escape(theme_name)}"></iframe>
  <footer><a href="{html.escape(preview_name, quote=True)}" target="_blank">单独打开并复制</a></footer>
</article>"""
        )
    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(base)} · 多主题对比</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#eef3f0;color:#21312b;font-family:"Microsoft YaHei",sans-serif}}
.hero{{padding:24px 28px;background:#0b6e4f;color:white}}.hero h1{{margin:0 0 6px;font-size:24px}}.hero p{{margin:0;opacity:.8}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:18px;padding:20px}}
.card{{overflow:hidden;border:1px solid #cad8d1;border-radius:14px;background:white;box-shadow:0 8px 24px rgba(20,60,45,.08)}}
.card header,.card footer{{display:flex;align-items:center;justify-content:space-between;padding:12px 14px}}
.card code{{color:#65736d}}iframe{{display:block;width:100%;height:680px;border:0;border-top:1px solid #e3e9e6;border-bottom:1px solid #e3e9e6}}
a{{color:#0b6e4f;font-weight:700;text-decoration:none}}
</style></head><body><section class="hero"><h1>多主题排版对比</h1><p>{html.escape(source_name)} · 共 {len(results)} 套主题</p></section>
<main class="grid">{''.join(cards)}</main></body></html>"""
    comparison_path.write_text(page, encoding="utf-8")
    return comparison_path


def generate_multi_theme(
    input_path: str | None,
    output_dir: str,
    theme_ids: list[str],
    api_config: ApiConfig,
    author: str = "",
    auto_repair: bool = True,
    max_repairs: int = 2,
    article_override: str | None = None,
    source_name: str | None = None,
    prompt_mode: str = "compact",
    cancel_event: threading.Event | None = None,
    progress: Progress | None = None,
) -> MultiThemeResult:
    log = progress or (lambda _: None)
    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if article_override is None:
        if not input_path:
            raise ValueError("多主题生成需要输入文件或编辑器正文。")
        article = read_document(input_path, str(destination))
    else:
        article = article_override.strip()
    if not article:
        raise ValueError("Markdown 编辑器正文为空。")
    resolved: list[str] = []
    for theme_id in theme_ids:
        selected = select_theme(article) if theme_id == "auto" else theme_id
        if selected not in resolved:
            resolved.append(selected)
    if not resolved:
        raise ValueError("请至少选择一个对比主题。")

    results: list[GenerationResult] = []
    for index, theme_id in enumerate(resolved, start=1):
        _check_cancel(cancel_event)
        log(f"多主题进度 {index}/{len(resolved)}：{theme_display(theme_id)}")
        results.append(
            generate_article(
                input_path=input_path,
                output_dir=str(destination),
                requested_theme=theme_id,
                api_config=api_config,
                author=author,
                auto_repair=auto_repair,
                max_repairs=max_repairs,
                article_override=article,
                source_name=source_name,
                prompt_mode=prompt_mode,
                cancel_event=cancel_event,
                progress=lambda message, prefix=theme_display(theme_id): log(f"[{prefix}] {message}"),
            )
        )
    comparison_path = _write_comparison_page(
        results,
        destination,
        source_name or input_path or "未命名.md",
    )
    log(f"已生成多主题对比页：{comparison_path.name}")
    return MultiThemeResult(results, comparison_path)

