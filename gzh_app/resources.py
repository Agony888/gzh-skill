from __future__ import annotations

import json
import importlib.util
import os
import re
import shutil
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


THEMES = {
    "auto": ("自动选择", ""),
    "moyu-green": ("摸鱼绿", "theme-moyu-green.md"),
    "red-white": ("红白色系", "theme-red-white.md"),
    "graphite-minimal": ("石墨极简风", "theme-graphite-minimal.md"),
    "zen-whitespace": ("留白禅意风", "theme-zen-whitespace.md"),
    "moyu-ticket": ("摸鱼票据风", "theme-moyu-ticket.md"),
    "olive-journal": ("橄榄手记", "theme-olive-journal.md"),
}


@dataclass(frozen=True, slots=True)
class ThemeSpec:
    theme_id: str
    name: str
    path: Path | None
    built_in: bool


@dataclass(frozen=True, slots=True)
class ThemeValidation:
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


THEME_REQUIRED_MARKERS = (
    "设计变量",
    "完整文章模板",
    "文章类型",
    "Markdown",
    "<section",
    "span leaf",
)


RUNTIME_RULES = r"""
# 独立运行版核心规则

## 输入结构
- `#` 是文章标题，`##` 是章节，`###` 是子章节。
- 开头 `>` 是引言卡片，后续 `>` 是引用；保留图片、GIF、代码、列表与表格。
- 自动按 `##` 顺序生成 01/02/03 章节编号；结语变体只允许用于末章。

## 必须执行的智能处理
- 每个正文段落主动选择 1～2 个核心短语，使用主题索引规定的下划线 CSS；不要整段标记。
- 引言核心词用当前主题高亮组件；目录只精选前三个核心看点。
- 有署名就沿用；没有署名则保留 `{{作者名}}` 与 `{{简介}}`，签名区全篇仅末尾一处。
- 原文已有签名/三连 CTA 时合并进唯一签名区，不得重复。
- 不增删原文实质内容，不遗漏段落、图片、列表、表格、代码或 Prompt。

## 组件装配
- 严格使用当前主题的完整文章模板骨架、文章类型配方和 Markdown 映射规则。
- 同一篇文章只使用当前主题与通用组件，禁止跨主题借用。
- 代码、命令和 Prompt 使用通用代码块；图片使用 `max-width:100%;height:auto`，禁止强制 `width:100%` 拉伸小图。
- 强调使用小标签、左竖条或主题高亮，不自行创造四周虚线框。

## 微信公众号平台红线
- 最终只能输出一个纯 `<section>…</section>` 正文片段。
- 禁止 `style/script/div/link` 标签，禁止 `class/id` 属性。
- 禁止 fixed/absolute/sticky、float、@media、@keyframes、grid、CSS 变量和外部字体。
- 全部样式必须内联；所有中文文字节点必须由 `<span leaf="">` 包裹。
- 中文正文使用全角标点；代码、URL、英文专名内部保持原样。
- 锚点级最强强调全文不超过 5 处，避免到处加粗。
""".strip()


def app_root() -> Path:
    """Return source root or PyInstaller extraction root."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[1]


def skill_root() -> Path:
    return app_root() / "vendor" / "gzh-design-skill"


def read_skill_file(relative: str) -> str:
    path = skill_root() / relative
    return path.read_text(encoding="utf-8")


def custom_themes_dir() -> Path:
    path = settings_dir() / "themes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _theme_manifest_path() -> Path:
    return custom_themes_dir() / "themes.json"


def _load_theme_manifest() -> list[dict]:
    path = _theme_manifest_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _save_theme_manifest(items: list[dict]) -> None:
    path = _theme_manifest_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def theme_specs(include_auto: bool = True) -> dict[str, ThemeSpec]:
    specs: dict[str, ThemeSpec] = {}
    for theme_id, (name, filename) in THEMES.items():
        if theme_id == "auto":
            if include_auto:
                specs[theme_id] = ThemeSpec(theme_id, name, None, True)
            continue
        specs[theme_id] = ThemeSpec(
            theme_id,
            name,
            skill_root() / "references" / filename,
            True,
        )
    root = custom_themes_dir()
    for item in _load_theme_manifest():
        theme_id = str(item.get("id", "")).strip()
        name = str(item.get("name", theme_id)).strip() or theme_id
        filename = str(item.get("file", "")).strip()
        path = root / filename
        if theme_id and theme_id not in specs and path.is_file():
            specs[theme_id] = ThemeSpec(theme_id, name, path, False)
    return specs


def theme_labels(include_auto: bool = True) -> dict[str, str]:
    return {
        f"{spec.name}（{theme_id}）": theme_id
        for theme_id, spec in theme_specs(include_auto=include_auto).items()
    }


def theme_display(theme_id: str) -> str:
    spec = theme_specs().get(theme_id)
    return spec.name if spec else theme_id


@lru_cache(maxsize=1)
def _load_component_linter():
    path = skill_root() / "scripts" / "component_lint.py"
    spec = importlib.util.spec_from_file_location("gzh_design_component_lint", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载主题组件校验器：{path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.lint_file


def inspect_theme_source(source_value: str) -> ThemeValidation:
    source = Path(source_value)
    if not source.is_file() or source.suffix.lower() != ".md":
        return ThemeValidation(("主题包必须是一个 .md 组件库文件。",), ())
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ThemeValidation((f"主题包无法按 UTF-8 读取：{exc}",), ())
    errors = [
        f"缺少主题章节或标记：{marker}"
        for marker in THEME_REQUIRED_MARKERS
        if marker not in text
    ]
    html_blocks = re.findall(r"```html\s*\n(.*?)```", text, re.I | re.S)
    if not html_blocks:
        errors.append("主题包没有 ```html 组件代码块。")
    warnings: list[str] = []
    if html_blocks:
        _, found = _load_component_linter()(str(source))
        errors.extend(message for level, message in found if level == "ERROR")
        warnings.extend(message for level, message in found if level == "WARN")
        joined_html = "\n".join(html_blocks)
        security_checks = (
            (r"</?(?:script|iframe|object|embed|link)\b", "出现不可导入或可能执行外部内容的标签"),
            (r"\son[a-z]+\s*=", "出现事件处理属性（如 onclick）"),
            (r"(?:href|src)\s*=\s*[\"']\s*(?:javascript|vbscript):", "出现危险 URL 协议"),
        )
        for pattern, message in security_checks:
            if re.search(pattern, joined_html, re.I):
                errors.append(message)
        if not any("<section" in block and "span leaf" in block for block in html_blocks):
            errors.append("HTML 组件代码块中缺少同时包含 <section> 与 span leaf 的有效组件。")
    return ThemeValidation(tuple(dict.fromkeys(errors)), tuple(dict.fromkeys(warnings)))


def validate_theme_source(text: str) -> list[str]:
    """Compatibility helper for marker-only callers; imports use inspect_theme_source."""
    return [
        f"缺少主题章节或标记：{marker}"
        for marker in THEME_REQUIRED_MARKERS
        if marker not in text
    ]


def import_custom_theme(
    source_value: str,
    name: str | None = None,
    theme_id: str | None = None,
    replace: bool = False,
) -> ThemeSpec:
    source = Path(source_value)
    if not source.is_file() or source.suffix.lower() != ".md":
        raise ValueError("主题包必须是一个 .md 组件库文件。")
    validation = inspect_theme_source(str(source))
    if validation.errors:
        raise ValueError(
            "主题包校验未通过：\n" + "\n".join(f"• {item}" for item in validation.errors)
        )
    text = source.read_text(encoding="utf-8")
    inferred_id = re.sub(r"^theme-", "", source.stem.lower())
    selected_id = re.sub(r"[^a-z0-9-]+", "-", (theme_id or inferred_id).strip().lower()).strip("-")
    if not selected_id:
        raise ValueError("主题 ID 必须包含英文字母、数字或连字符。")
    if selected_id in THEMES:
        raise ValueError("自定义主题 ID 不能与内置主题重复。")
    heading = re.search(r"^#\s+(.+)$", text, re.M)
    inferred_name = heading.group(1).strip() if heading else selected_id
    selected_name = (name or inferred_name).strip() or selected_id
    existing = theme_specs(include_auto=False).get(selected_id)
    if existing and not replace:
        raise FileExistsError(f"主题 ID 已存在：{selected_id}")
    filename = f"theme-{selected_id}.md"
    destination = custom_themes_dir() / filename
    destination.write_text(text, encoding="utf-8")
    items = [item for item in _load_theme_manifest() if str(item.get("id")) != selected_id]
    items.append({"id": selected_id, "name": selected_name, "file": filename})
    _save_theme_manifest(items)
    return ThemeSpec(selected_id, selected_name, destination, False)


def remove_custom_theme(theme_id: str) -> None:
    spec = theme_specs(include_auto=False).get(theme_id)
    if spec is None or spec.built_in:
        raise ValueError("只能删除用户导入的主题。")
    if spec.path and spec.path.exists():
        spec.path.unlink()
    _save_theme_manifest([item for item in _load_theme_manifest() if str(item.get("id")) != theme_id])


def export_custom_theme(theme_id: str, destination_value: str) -> Path:
    spec = theme_specs(include_auto=False).get(theme_id)
    if spec is None or spec.path is None:
        raise ValueError(f"找不到主题：{theme_id}")
    destination = Path(destination_value)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(spec.path, destination)
    return destination


def select_theme(article: str) -> str:
    """Deterministic first-pass selection matching the skill's routing rules."""
    text = article.lower()
    rules = (
        ("moyu-ticket", ("对比", "横评", "测评", "评分", "票据", "工具比较")),
        ("olive-journal", ("复盘", "案例", "内刊", "手记", "系统性", "深度评测")),
        ("zen-whitespace", ("禅", "冥想", "极简生活", "随笔", "留白", "艺术")),
        ("graphite-minimal", ("设计", "科技评论", "品牌", "专业观点", "产品设计")),
        ("red-white", ("深度分析", "观点", "力量", "批判", "评论")),
    )
    for theme_id, keywords in rules:
        if any(word in text for word in keywords):
            return theme_id
    return "moyu-green"


def build_skill_context(theme_id: str, prompt_mode: str = "compact") -> str:
    spec = theme_specs().get(theme_id)
    if spec is None or spec.path is None:
        raise ValueError(f"无法读取自动主题：{theme_id}")
    workflow = (
        "# gzh-design-skill 完整工作流\n" + read_skill_file("SKILL.md")
        if prompt_mode == "full"
        else RUNTIME_RULES
    )
    return "\n\n".join(
        (
            workflow,
            "# 主题索引\n" + read_skill_file("references/theme-index.md"),
            f"# 当前主题组件库：{theme_display(theme_id)}\n" + spec.path.read_text(encoding="utf-8"),
            "# 通用组件库\n" + read_skill_file("references/common-components.md"),
        )
    )


def estimate_tokens(text: str) -> int:
    """Fast UI estimate: CJK tends toward one token/character; ASCII about one/four."""
    cjk = sum(1 for char in text if "\u3400" <= char <= "\u9fff")
    other = max(0, len(text) - cjk)
    return max(1, cjk + (other + 3) // 4)


def estimate_request_tokens(article: str, theme_id: str, prompt_mode: str) -> int:
    selected = select_theme(article) if theme_id == "auto" else theme_id
    return estimate_tokens(build_skill_context(selected, prompt_mode) + article) + 500


def preview_template() -> str:
    return read_skill_file("assets/preview-template.html")


def settings_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home()))
    path = base / "GzhDesignPublisher"
    path.mkdir(parents=True, exist_ok=True)
    return path

