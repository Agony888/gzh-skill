from __future__ import annotations

import os
import queue
import re
import threading
import traceback
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

from . import __version__
from .api_client import (
    PROTOCOL_DEEPSEEK,
    PROTOCOL_OPENAI_CHAT,
    PROTOCOL_OPENAI_COMPAT,
    PROTOCOL_OPENAI_RESPONSES,
    ApiRequestCancelled,
    ApiConfig,
    ModelResponse,
    test_connection,
    validate_api_address,
)
from .documents import convert_docx_to_markdown, read_document
from .friendly_errors import describe_error
from .generator import (
    GenerationCancelled,
    GenerationResult,
    MultiThemeResult,
    generate_article,
    generate_multi_theme,
)
from .markdown_preview import inline_segments, parse_markdown_preview
from .preview_tools import write_markdown_preview, write_theme_gallery
from .markdown_tools import numbered_markdown_lines, prefix_markdown_lines, wrap_markdown_text
from .profiles import ModelProfile, delete_profile, load_profiles, upsert_profile
from .resources import (
    THEMES,
    custom_themes_dir,
    estimate_request_tokens,
    export_custom_theme,
    import_custom_theme,
    inspect_theme_source,
    remove_custom_theme,
    theme_labels,
    theme_specs,
)
from .settings import load_settings, save_settings
from .ui_layout import build_main_ui


PROTOCOLS = {
    "OpenAI Responses": PROTOCOL_OPENAI_RESPONSES,
    "OpenAI Chat Completions": PROTOCOL_OPENAI_CHAT,
    "DeepSeek Chat Completions": PROTOCOL_DEEPSEEK,
    "通用 OpenAI 兼容": PROTOCOL_OPENAI_COMPAT,
}
PROTOCOL_DEFAULTS = {
    "OpenAI Responses": ("https://api.openai.com/v1", "gpt-5.4-mini"),
    "OpenAI Chat Completions": ("https://api.openai.com/v1", "gpt-5.4-mini"),
    "DeepSeek Chat Completions": ("https://api.deepseek.com", "deepseek-v4-flash"),
    "通用 OpenAI 兼容": ("http://localhost:11434/v1", "自定义模型名"),
}
PROTOCOL_LABEL_BY_VALUE = {value: label for label, value in PROTOCOLS.items()}
THEME_LABELS = {f"{name}（{theme_id}）": theme_id for theme_id, (name, _) in THEMES.items()}
THEME_BY_ID = {theme_id: label for label, theme_id in THEME_LABELS.items()}
OPENAI_REASONING = {
    "默认（不发送参数）": "",
    "none（不推理）": "none",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
}
OPENAI_REASONING_BY_VALUE = {value: label for label, value in OPENAI_REASONING.items()}
DEEPSEEK_THINKING = {
    "关闭思考": ("disabled", ""),
    "开启思考（high）": ("enabled", "high"),
    "开启思考（max）": ("enabled", "max"),
}
DEEPSEEK_BY_VALUE = {
    "disabled": "关闭思考",
    "enabled_high": "开启思考（high）",
    "enabled_max": "开启思考（max）",
}
PROMPT_MODES = {
    "精简规则（省 Token，推荐）": "compact",
    "完整 Skill（信息最全）": "full",
}
PROMPT_MODE_BY_VALUE = {value: label for label, value in PROMPT_MODES.items()}


class MainWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"公众号 AI 排版器 · gzh-design v{__version__}")
        self.geometry("1220x860")
        self.minsize(1000, 700)
        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._busy = False
        self._document_dirty = False
        self._saved_text = ""
        self._last_preview: Path | None = None
        self._markdown_browser_preview: Path | None = None
        self._highlight_job: str | None = None
        self._cancel_event = threading.Event()
        self._settings = load_settings()
        self._active_page = "editor"
        self._active_profile_name = str(self._settings.get("last_profile", "OpenAI 日常排版"))
        self._profiles = load_profiles()
        self.comparison_theme_vars: dict[str, tk.BooleanVar] = {}
        self._make_variables()
        self._build_ui()
        self._on_protocol_changed(first_load=True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._drain_events)

    def _make_variables(self) -> None:
        s = self._settings
        self._reload_theme_labels()
        self.protocol_var = tk.StringVar(value=s["protocol"])
        self.base_url_var = tk.StringVar(value=s["base_url"])
        self.api_key_var = tk.StringVar()
        self.model_var = tk.StringVar(value=s["model"])
        self.openai_reasoning_var = tk.StringVar(
            value=OPENAI_REASONING_BY_VALUE.get(s.get("reasoning", ""), "默认（不发送参数）")
        )
        self.deepseek_thinking_var = tk.StringVar(
            value=DEEPSEEK_BY_VALUE.get(s.get("deepseek_thinking", "enabled_high"), "开启思考（high）")
        )
        self.max_output_var = tk.IntVar(value=int(s.get("max_output_tokens", 32768)))
        self.request_timeout_var = tk.IntVar(value=int(s.get("request_timeout", 300)))
        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar(value=s["output_dir"])
        self.theme_var = tk.StringVar(value=self.theme_by_id.get(s["theme"], self.theme_by_id["auto"]))
        self.prompt_mode_var = tk.StringVar(
            value=PROMPT_MODE_BY_VALUE.get(s.get("prompt_mode", "compact"), "精简规则（省 Token，推荐）")
        )
        self.author_var = tk.StringVar(value=s["author"])
        self.auto_repair_var = tk.BooleanVar(value=s["auto_repair"])
        self.auto_open_var = tk.BooleanVar(value=s["auto_open"])
        self.status_var = tk.StringVar(value="就绪")
        self.editor_info_var = tk.StringVar(value="0 字符 · 预计请求 0 tokens")
        self.model_summary_var = tk.StringVar()

    def _build_ui(self) -> None:
        build_main_ui(self, self.theme_labels, PROMPT_MODES)
        self._configure_editor_tags()
        self._configure_preview_tags()
        self.editor.bind("<<Modified>>", self._on_editor_modified)
        self.editor.bind("<Control-s>", self._save_markdown)
        self.editor.bind("<Control-o>", self._choose_input)
        self.editor.bind("<Control-b>", self._format_bold)
        self.editor.bind("<Control-i>", self._format_italic)
        self.editor.bind("<Control-u>", self._format_underline)
        self.editor.bind("<Control-k>", self._insert_link_snippet)
        self.editor.bind("<Control-Shift-C>", self._format_code_block)
        self.editor.bind("<Tab>", self._insert_spaces)
        self._rebuild_theme_checkboxes()
        self._refresh_theme_tree()
        self._update_model_summary()
        self._render_markdown_preview("")
        return

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.configure(bg="#F6F8F7")
        style.configure(".", font=("Microsoft YaHei UI", 10), foreground="#24342E")
        style.configure("TFrame", background="#F6F8F7")
        style.configure("TLabel", background="#F6F8F7", foreground="#24342E")
        style.configure(
            "TButton",
            background="#FFFFFF",
            foreground="#24342E",
            bordercolor="#CBD8D2",
            lightcolor="#FFFFFF",
            darkcolor="#CBD8D2",
            padding=(10, 6),
        )
        style.map(
            "TButton",
            background=[("active", "#EAF4EF"), ("pressed", "#DCEDE5"), ("disabled", "#EEF1EF")],
            foreground=[("disabled", "#98A29E")],
        )
        style.configure(
            "TEntry", fieldbackground="#FFFFFF", bordercolor="#C9D6D0", lightcolor="#FFFFFF", darkcolor="#C9D6D0"
        )
        style.configure(
            "TCombobox", fieldbackground="#FFFFFF", background="#FFFFFF", bordercolor="#C9D6D0"
        )
        style.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")])
        style.configure("TSpinbox", fieldbackground="#FFFFFF", bordercolor="#C9D6D0")
        style.configure("TCheckbutton", background="#F6F8F7", foreground="#24342E")
        style.map("TCheckbutton", background=[("active", "#F6F8F7")])
        style.configure(
            "Card.TLabelframe",
            background="#F6F8F7",
            bordercolor="#CEDBD5",
            lightcolor="#CEDBD5",
            darkcolor="#CEDBD5",
            relief="solid",
        )
        style.configure(
            "Card.TLabelframe.Label",
            background="#F6F8F7",
            foreground="#173C2F",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.configure("TNotebook", background="#F6F8F7", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(12, 7), background="#E8EEEB", foreground="#52615B")
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#FFFFFF"), ("active", "#EAF4EF")],
            foreground=[("selected", "#0B6E4F")],
        )
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
        style.configure("Hint.TLabel", foreground="#66736E")
        style.configure("Hero.TFrame", background="#EAF5EF", borderwidth=1, relief="solid")
        style.configure(
            "HeroTitle.TLabel",
            background="#EAF5EF",
            font=("Microsoft YaHei UI", 18, "bold"),
            foreground="#0E3B2E",
        )
        style.configure(
            "HeroHint.TLabel", background="#EAF5EF", font=("Microsoft YaHei UI", 10), foreground="#47675B"
        )
        style.configure("Version.TLabel", background="#EAF5EF", foreground="#0B6E4F", font=("Consolas", 10, "bold"))
        style.configure(
            "Primary.TButton",
            background="#0B6E4F",
            foreground="#FFFFFF",
            bordercolor="#0B6E4F",
            lightcolor="#0B6E4F",
            darkcolor="#084C38",
            font=("Microsoft YaHei UI", 10, "bold"),
            padding=(14, 7),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#13815E"), ("pressed", "#084C38"), ("disabled", "#A9BDB5")],
            foreground=[("disabled", "#EEF4F1")],
        )
        style.configure("Tool.TButton", padding=(8, 4), background="#FFFFFF")
        style.configure("Status.TLabel", foreground="#0B6E4F")
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(6, weight=1)

        hero = ttk.Frame(container, padding=(14, 12), style="Hero.TFrame")
        hero.grid(row=0, column=0, sticky="ew")
        hero.columnconfigure(0, weight=1)
        ttk.Label(hero, text="公众号 AI 排版器", style="HeroTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            hero,
            text="独立 EXE · Markdown 富编辑工具栏 · Word 转 Markdown · OpenAI / DeepSeek / 自定义兼容模型 · API Key 不落盘",
            style="HeroHint.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(hero, text=f"v{__version__}", style="Version.TLabel").grid(row=0, column=1, rowspan=2, sticky="e")

        api = ttk.LabelFrame(container, text="模型服务", padding=9, style="Card.TLabelframe")
        api.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        api.columnconfigure(1, weight=1)
        api.columnconfigure(3, weight=1)
        ttk.Label(api, text="协议").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        protocol = ttk.Combobox(api, textvariable=self.protocol_var, values=list(PROTOCOLS), state="readonly")
        protocol.grid(row=0, column=1, sticky="ew", pady=3)
        protocol.bind("<<ComboboxSelected>>", lambda _: self._on_protocol_changed())
        ttk.Label(api, text="模型名").grid(row=0, column=2, sticky="w", padx=(14, 8), pady=3)
        self.model_combo = ttk.Combobox(api, textvariable=self.model_var, state="normal")
        self.model_combo.grid(row=0, column=3, sticky="ew", pady=3)

        ttk.Label(api, text="API 地址").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(api, textvariable=self.base_url_var).grid(row=1, column=1, columnspan=3, sticky="ew", pady=3)
        ttk.Label(api, text="API Key").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(api, textvariable=self.api_key_var, show="●").grid(row=2, column=1, sticky="ew", pady=3)
        ttk.Label(api, text="推理/思考").grid(row=2, column=2, sticky="w", padx=(14, 8), pady=3)
        self.reasoning_combo = ttk.Combobox(api, state="readonly")
        self.reasoning_combo.grid(row=2, column=3, sticky="ew", pady=3)

        ttk.Label(api, text="最大输出").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Spinbox(
            api, from_=1024, to=131072, increment=1024, textvariable=self.max_output_var, width=14
        ).grid(row=3, column=1, sticky="w", pady=3)
        ttk.Label(api, text="tokens；模型上限较小时请调低", style="Hint.TLabel").grid(
            row=3, column=2, columnspan=2, sticky="w", padx=(14, 0), pady=3
        )

        content = ttk.LabelFrame(container, text="文章与输出", padding=9, style="Card.TLabelframe")
        content.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        content.columnconfigure(1, weight=1)
        content.columnconfigure(3, weight=1)
        ttk.Label(content, text="源文件").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(content, textvariable=self.input_var).grid(row=0, column=1, columnspan=2, sticky="ew", pady=3)
        file_actions = ttk.Frame(content)
        file_actions.grid(row=0, column=3, sticky="e", padx=(8, 0))
        ttk.Button(file_actions, text="打开并载入…", command=self._choose_input).pack(side="left")
        ttk.Button(file_actions, text="Word 转 Markdown…", command=self._convert_word_to_markdown).pack(
            side="left", padx=(6, 0)
        )
        ttk.Label(content, text="输出目录").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(content, textvariable=self.output_var).grid(row=1, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Button(content, text="选择…", command=self._choose_output).grid(row=1, column=3, sticky="e", padx=(8, 0))

        ttk.Label(content, text="排版主题").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=3)
        theme_combo = ttk.Combobox(content, textvariable=self.theme_var, values=list(THEME_LABELS), state="readonly")
        theme_combo.grid(row=2, column=1, sticky="ew", pady=3)
        theme_combo.bind("<<ComboboxSelected>>", lambda _: self._schedule_editor_update())
        ttk.Label(content, text="提示词").grid(row=2, column=2, sticky="w", padx=(14, 8), pady=3)
        prompt_combo = ttk.Combobox(
            content, textvariable=self.prompt_mode_var, values=list(PROMPT_MODES), state="readonly"
        )
        prompt_combo.grid(row=2, column=3, sticky="ew", pady=3)
        prompt_combo.bind("<<ComboboxSelected>>", lambda _: self._schedule_editor_update())

        ttk.Label(content, text="作者署名").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(content, textvariable=self.author_var).grid(row=3, column=1, columnspan=3, sticky="ew", pady=3)

        options = ttk.Frame(container)
        options.grid(row=4, column=0, sticky="ew", pady=8)
        ttk.Checkbutton(options, text="校验失败时自动修复（最多 2 轮）", variable=self.auto_repair_var).pack(side="left")
        ttk.Checkbutton(options, text="生成后打开预览", variable=self.auto_open_var).pack(side="left", padx=(18, 0))

        actions = ttk.Frame(container)
        actions.grid(row=5, column=0, sticky="ew")
        self.test_button = ttk.Button(actions, text="测试模型连接", command=self._start_test)
        self.test_button.pack(side="left")
        self.generate_button = ttk.Button(
            actions, text="生成公众号 HTML", command=self._start_generate, style="Primary.TButton"
        )
        self.generate_button.pack(side="left", padx=(8, 0))
        self.cancel_button = ttk.Button(actions, text="取消", command=self._cancel, state="disabled")
        self.cancel_button.pack(side="left", padx=(8, 0))
        self.open_button = ttk.Button(actions, text="打开上次预览", command=self._open_last, state="disabled")
        self.open_button.pack(side="left", padx=(8, 0))
        ttk.Label(actions, textvariable=self.status_var).pack(side="right")

        notebook = ttk.Notebook(container)
        notebook.grid(row=6, column=0, sticky="nsew", pady=(10, 0))
        editor_tab = ttk.Frame(notebook, padding=6)
        log_tab = ttk.Frame(notebook, padding=6)
        notebook.add(editor_tab, text="Markdown 编辑器")
        notebook.add(log_tab, text="运行日志")
        editor_tab.columnconfigure(0, weight=1)
        editor_tab.rowconfigure(2, weight=1)
        log_tab.columnconfigure(0, weight=1)
        log_tab.rowconfigure(0, weight=1)

        editor_bar = ttk.Frame(editor_tab)
        editor_bar.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        ttk.Button(editor_bar, text="新建", command=self._new_document, style="Tool.TButton").pack(side="left")
        ttk.Button(editor_bar, text="保存 Markdown…", command=self._save_markdown, style="Tool.TButton").pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(
            editor_bar, text="Word 转 Markdown…", command=self._convert_word_to_markdown, style="Tool.TButton"
        ).pack(side="left", padx=(6, 0))
        ttk.Button(editor_bar, text="撤销", command=self._undo_editor, style="Tool.TButton").pack(
            side="left", padx=(14, 0)
        )
        ttk.Button(editor_bar, text="重做", command=self._redo_editor, style="Tool.TButton").pack(side="left", padx=(6, 0))
        ttk.Label(editor_bar, textvariable=self.editor_info_var, style="Hint.TLabel").pack(side="right")

        format_area = ttk.Frame(editor_tab)
        format_area.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        format_primary = ttk.Frame(format_area)
        format_primary.pack(fill="x")
        format_secondary = ttk.Frame(format_area)
        format_secondary.pack(fill="x", pady=(4, 0))
        self._format_rows = (format_primary, format_secondary)

        def tool(parent, label: str, command, width: int | None = None):
            button = ttk.Button(parent, text=label, command=command, style="Tool.TButton", width=width)
            button.pack(side="left", padx=(0, 5))
            return button

        tool(format_primary, "H1", lambda: self._apply_heading(1), 4)
        tool(format_primary, "H2", lambda: self._apply_heading(2), 4)
        tool(format_primary, "H3", lambda: self._apply_heading(3), 4)
        ttk.Separator(format_primary, orient="vertical").pack(side="left", fill="y", padx=(2, 7))
        tool(format_primary, "加粗", self._format_bold)
        tool(format_primary, "斜体", self._format_italic)
        tool(format_primary, "下划线", self._format_underline)
        tool(format_primary, "删除线", self._format_strikethrough)
        tool(format_primary, "高亮", self._format_highlight)
        tool(format_primary, "行内代码", self._format_inline_code)

        tool(format_secondary, "引用", self._format_quote)
        tool(format_secondary, "无序列表", self._format_bullet_list)
        tool(format_secondary, "有序列表", self._format_numbered_list)
        tool(format_secondary, "代码块", self._format_code_block)
        tool(format_secondary, "链接", self._insert_link_snippet)
        tool(format_secondary, "图片", self._insert_image_snippet)
        tool(format_secondary, "表格", self._insert_table_snippet)
        self.editor = scrolledtext.ScrolledText(
            editor_tab,
            wrap="word",
            undo=True,
            maxundo=-1,
            font=("Microsoft YaHei UI", 11),
            background="#FFFFFF",
            foreground="#1F2D28",
            insertbackground="#0B6E4F",
            selectbackground="#CFE8DD",
            relief="flat",
            borderwidth=0,
         …9928 tokens truncated…      "auto_open": self.auto_open_var.get(),
                "comparison_themes": [
                    theme_id for theme_id, variable in self.comparison_theme_vars.items() if variable.get()
                ],
                "last_profile": self._active_profile_name,
                "preview_visible": True,
            }
        )

    def _set_busy(self, value: bool, status: str, cancellable: bool = False) -> None:
        self._busy = value
        state = "disabled" if value else "normal"
        self.test_button.configure(state=state)
        self.generate_button.configure(state=state)
        self.multi_generate_button.configure(state=state)
        self.cancel_button.configure(state="normal" if value and cancellable else "disabled")
        self.status_var.set(status)

    def _append_log(self, line: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", line.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _worker(self, function) -> None:
        try:
            self._events.put(("done", function()))
        except GenerationCancelled as exc:
            self._events.put(("cancelled", exc))
        except Exception as exc:
            self._events.put(("error", (exc, traceback.format_exc())))

    def _start_test(self) -> None:
        if self._busy:
            return
        try:
            config = self._api_config()
            if not config.api_key and config.protocol != PROTOCOL_OPENAI_COMPAT:
                raise ValueError("请填写 API Key。")
        except Exception as exc:
            self._show_error_dialog(exc, "")
            return
        self._persist()
        self._cancel_event.clear()
        self._append_log(f"测试 {self.protocol_var.get()} / {config.model}……")
        self._set_busy(True, "正在测试连接", cancellable=True)

        def work():
            try:
                return ("test", test_connection(config, self._cancel_event))
            except ApiRequestCancelled as exc:
                raise GenerationCancelled(str(exc)) from exc

        threading.Thread(target=self._worker, args=(work,), daemon=True).start()

    def _start_generate(self) -> None:
        if self._busy:
            return
        article = self._article_text().strip()
        if not article:
            messagebox.showerror("输入错误", "请打开文章或在 Markdown 编辑器中输入正文。", parent=self)
            return
        input_path = self.input_var.get().strip() or None
        output_dir = self.output_var.get().strip() or (
            str(Path(input_path).parent) if input_path else str(Path.home() / "Documents")
        )
        try:
            config = self._api_config()
            if not config.api_key and config.protocol != PROTOCOL_OPENAI_COMPAT:
                raise ValueError("请填写 API Key。")
        except Exception as exc:
            self._show_error_dialog(exc, "")
            return
        self.output_var.set(output_dir)
        self._persist()
        self._cancel_event.clear()
        self._append_log("—" * 52)
        self._set_busy(True, "正在生成", cancellable=True)
        requested_theme = self.theme_labels.get(self.theme_var.get(), "auto")
        author = self.author_var.get().strip()
        auto_repair = self.auto_repair_var.get()
        prompt_mode = PROMPT_MODES[self.prompt_mode_var.get()]
        source_name = Path(input_path).name if input_path else "未命名.md"

        def progress(message: str) -> None:
            self._events.put(("log", message))

        def work():
            result = generate_article(
                input_path=input_path,
                output_dir=output_dir,
                requested_theme=requested_theme,
                api_config=config,
                author=author,
                auto_repair=auto_repair,
                article_override=article,
                source_name=source_name,
                prompt_mode=prompt_mode,
                cancel_event=self._cancel_event,
                progress=progress,
            )
            return ("generate", result)

        threading.Thread(target=self._worker, args=(work,), daemon=True).start()

    def _start_multi_generate(self) -> None:
        if self._busy:
            return
        article = self._article_text().strip()
        if not article:
            messagebox.showerror("输入错误", "请先在文章编辑页输入或载入正文。", parent=self)
            self._show_page("editor")
            return
        theme_ids = [theme_id for theme_id, variable in self.comparison_theme_vars.items() if variable.get()]
        if not theme_ids:
            messagebox.showerror("没有选择主题", "请至少勾选一个对比主题。", parent=self)
            return
        try:
            config = self._api_config()
            if not config.api_key and config.protocol != PROTOCOL_OPENAI_COMPAT:
                raise ValueError("请打开“AI 模型”填写 API Key。")
            prompt_mode = PROMPT_MODES[self.prompt_mode_var.get()]
            per_theme = {
                theme_id: estimate_request_tokens(article, theme_id, prompt_mode)
                for theme_id in theme_ids
            }
        except Exception as exc:
            self._show_error_dialog(exc, "")
            return
        if len(theme_ids) > 1 and not messagebox.askyesno(
            "确认多主题生成",
            f"将连续请求 {len(theme_ids)} 套主题。\n"
            f"预计首次输入合计约 {sum(per_theme.values()):,} tokens；"
            f"若每套都触发两轮修复，最多约 {sum(per_theme.values()) * 3:,} 输入 tokens。\n"
            "实际费用由模型服务商计费规则决定。继续生成？",
            parent=self,
        ):
            return
        input_path = self.input_var.get().strip() or None
        output_dir = self.output_var.get().strip() or (
            str(Path(input_path).parent) if input_path else str(Path.home() / "Documents")
        )
        author = self.author_var.get().strip()
        auto_repair = self.auto_repair_var.get()
        prompt_mode = PROMPT_MODES[self.prompt_mode_var.get()]
        source_name = Path(input_path).name if input_path else "未命名.md"
        self.output_var.set(output_dir)
        self._persist()
        self._cancel_event.clear()
        self._append_log("—" * 52)
        self._append_log(f"开始多主题生成：{', '.join(theme_ids)}")
        self._set_busy(True, "正在生成多主题", cancellable=True)

        def progress(message: str) -> None:
            self._events.put(("log", message))

        def work():
            result = generate_multi_theme(
                input_path=input_path,
                output_dir=output_dir,
                theme_ids=theme_ids,
                api_config=config,
                author=author,
                auto_repair=auto_repair,
                article_override=article,
                source_name=source_name,
                prompt_mode=prompt_mode,
                cancel_event=self._cancel_event,
                progress=progress,
            )
            return ("multi", result)

        threading.Thread(target=self._worker, args=(work,), daemon=True).start()

    def _cancel(self) -> None:
        if self._busy:
            self._cancel_event.set()
            self.cancel_button.configure(state="disabled")
            self.status_var.set("正在取消")
            self._append_log("已请求取消；当前网络请求结束后停止。")

    def _show_error_dialog(self, error: Exception, trace: str) -> None:
        friendly = describe_error(error, trace)
        dialog = tk.Toplevel(self)
        self._error_dialog = dialog
        dialog.title(friendly.title)
        dialog.geometry("680x520")
        dialog.minsize(600, 440)
        dialog.transient(self)
        dialog.grab_set()
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=friendly.title, style="PageTitle.TLabel").pack(anchor="w")
        ttk.Label(body, text=friendly.summary, wraplength=620, justify="left").pack(anchor="w", pady=(8, 10))
        actions_box = ttk.LabelFrame(body, text="建议处理", padding=10, style="Card.TLabelframe")
        actions_box.pack(fill="x")
        for index, action in enumerate(friendly.actions, start=1):
            ttk.Label(actions_box, text=f"{index}. {action}", wraplength=600, justify="left").pack(anchor="w", pady=2)
        ttk.Label(body, text="技术详情", style="PageHint.TLabel").pack(anchor="w", pady=(12, 5))
        details = scrolledtext.ScrolledText(body, wrap="word", height=10, font=("Consolas", 9))
        details.pack(fill="both", expand=True)
        details.insert("1.0", friendly.details)
        details.configure(state="disabled")
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(10, 0))

        def copy_details() -> None:
            self.clipboard_clear()
            self.clipboard_append(friendly.details)
            self.update_idletasks()
            self.status_var.set("诊断信息已复制")

        def close_dialog() -> None:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()
            model_dialog = getattr(self, "_model_dialog", None)
            if model_dialog is not None and model_dialog.winfo_exists():
                model_dialog.grab_set()

        ttk.Button(buttons, text="复制诊断信息", command=copy_details).pack(side="left")
        ttk.Button(buttons, text="关闭", command=close_dialog, style="Primary.TButton").pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "cancelled":
                    self._append_log(str(payload))
                    self._set_busy(False, "已取消")
                elif kind == "error":
                    exc, trace = payload
                    self._append_log(f"失败：{exc}")
                    self._append_log(trace)
                    self._set_busy(False, "失败")
                    self._show_error_dialog(exc, trace)
                elif kind == "done":
                    operation, result = payload
                    self._set_busy(False, "完成")
                    if operation == "test":
                        assert isinstance(result, ModelResponse)
                        usage_text = (
                            f"\n用量：{result.usage.total_tokens:,} tokens"
                            if result.usage.total_tokens
                            else "\n服务商未返回 Token 用量。"
                        )
                        self._append_log(f"连接成功，模型返回：{result.text}{usage_text}")
                        messagebox.showinfo("连接成功", f"模型返回：{result.text}{usage_text}", parent=self)
                    elif operation == "multi":
                        self._handle_multi_generation(result)
                    else:
                        self._handle_generation(result)
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _handle_generation(self, result: GenerationResult) -> None:
        self._last_preview = result.preview_path
        self.open_button.configure(state="normal")
        for warning in result.warnings:
            self._append_log(f"警告：{warning}")
        messagebox.showinfo(
            "生成完成",
            f"正文：{result.content_path}\n预览：{result.preview_path}\n"
            f"自动修复：{result.repair_rounds} 轮\n请求：{result.request_count} 次\n"
            + (
                f"实际用量：{result.usage.total_tokens:,} tokens"
                if result.usage.total_tokens
                else "实际用量：服务商未返回"
            ),
            parent=self,
        )
        if self.auto_open_var.get():
            self._open_last()

    def _handle_multi_generation(self, result: MultiThemeResult) -> None:
        self._last_preview = result.comparison_path
        self.open_button.configure(state="normal")
        for item in result.results:
            for warning in item.warnings:
                self._append_log(f"[{item.theme_id}] 警告：{warning}")
        messagebox.showinfo(
            "多主题生成完成",
            f"已生成 {len(result.results)} 套主题。\n对比总览：{result.comparison_path}\n"
            f"请求：{result.request_count} 次\n"
            + (
                f"实际用量：{result.usage.total_tokens:,} tokens"
                if result.usage.total_tokens
                else "实际用量：服务商未返回"
            ),
            parent=self,
        )
        if self.auto_open_var.get():
            self._open_last()

    def _open_last(self) -> None:
        if self._last_preview and self._last_preview.exists():
            webbrowser.open(self._last_preview.as_uri())

    def _preview_base_dir(self) -> Path:
        source = self.input_var.get().strip()
        if source:
            return Path(source).expanduser().resolve().parent
        output = self.output_var.get().strip()
        return Path(output).expanduser().resolve() if output else Path.cwd()

    def _write_markdown_browser_preview(self, text: str | None = None) -> Path:
        content = self._article_text() if text is None else text
        title = Path(self.input_var.get().strip() or "未命名 Markdown").stem
        self._markdown_browser_preview = write_markdown_preview(
            content,
            title,
            self._preview_base_dir(),
        )
        return self._markdown_browser_preview

    def _open_markdown_browser_preview(self) -> None:
        path = self._write_markdown_browser_preview()
        webbrowser.open(path.as_uri())
        self.status_var.set("完整 Markdown 预览已打开，将随编辑自动刷新")

    def _refresh_theme_registry(self) -> None:
        current_id = self.theme_labels.get(self.theme_var.get(), "auto")
        self._reload_theme_labels()
        self.theme_combo.configure(values=list(self.theme_labels))
        self.theme_var.set(self.theme_by_id.get(current_id, self.theme_by_id["auto"]))
        self._rebuild_theme_checkboxes()
        self._refresh_theme_tree()
        self._schedule_editor_update()

    def _selected_theme_id(self) -> str | None:
        selected = self.theme_tree.selection()
        return selected[0] if selected else None

    def _import_theme(self) -> None:
        source = filedialog.askopenfilename(
            title="选择 gzh-design 主题组件库",
            filetypes=(("Markdown 主题包", "*.md"), ("所有文件", "*.*")),
        )
        if not source:
            return
        validation = inspect_theme_source(source)
        if validation.errors:
            self._show_error_dialog(
                ValueError("主题包校验未通过：\n" + "\n".join(f"• {item}" for item in validation.errors)),
                "",
            )
            return
        if validation.warnings and not messagebox.askyesno(
            "主题包存在警告",
            "\n".join(f"• {item}" for item in validation.warnings)
            + "\n\n这些警告不会违反平台红线，仍要导入吗？",
            parent=self,
        ):
            return
        inferred_id = re.sub(r"^theme-", "", Path(source).stem.lower())
        theme_id = simpledialog.askstring(
            "主题 ID",
            "输入英文主题 ID（字母、数字、连字符）：",
            initialvalue=inferred_id,
            parent=self,
        )
        if not theme_id:
            return
        name = simpledialog.askstring("主题名称", "输入显示名称：", initialvalue=theme_id, parent=self)
        if not name:
            return
        try:
            spec = import_custom_theme(source, name=name, theme_id=theme_id)
        except FileExistsError:
            if not messagebox.askyesno("主题已存在", f"覆盖主题“{theme_id}”？", parent=self):
                return
            try:
                spec = import_custom_theme(source, name=name, theme_id=theme_id, replace=True)
            except Exception as exc:
                self._show_error_dialog(exc, traceback.format_exc())
                return
        except Exception as exc:
            self._show_error_dialog(exc, traceback.format_exc())
            return
        self._refresh_theme_registry()
        self.theme_tree.selection_set(spec.theme_id)
        self.theme_tree.see(spec.theme_id)
        messagebox.showinfo("主题导入成功", f"{spec.name}（{spec.theme_id}）已加入主题库。", parent=self)

    def _preview_theme(self) -> None:
        theme_id = self._selected_theme_id()
        if not theme_id:
            messagebox.showinfo("选择主题", "请先选择一个主题。", parent=self)
            return
        spec = theme_specs(include_auto=False).get(theme_id)
        if spec is None:
            return
        try:
            path = write_theme_gallery(spec)
        except Exception as exc:
            self._show_error_dialog(exc, traceback.format_exc())
            return
        webbrowser.open(path.as_uri())
        self.status_var.set(f"已打开主题组件预览：{spec.name}")

    def _export_theme(self) -> None:
        theme_id = self._selected_theme_id()
        if not theme_id:
            messagebox.showinfo("选择主题", "请先在列表中选择一个主题。", parent=self)
            return
        spec = theme_specs(include_auto=False).get(theme_id)
        if spec is None:
            return
        destination = filedialog.asksaveasfilename(
            title="导出主题包",
            defaultextension=".md",
            initialfile=f"theme-{theme_id}.md",
            filetypes=(("Markdown 主题包", "*.md"),),
        )
        if not destination:
            return
        try:
            exported = export_custom_theme(theme_id, destination)
        except Exception as exc:
            self._show_error_dialog(exc, traceback.format_exc())
            return
        messagebox.showinfo("导出完成", str(exported), parent=self)

    def _delete_theme(self) -> None:
        theme_id = self._selected_theme_id()
        if not theme_id:
            messagebox.showinfo("选择主题", "请先选择要删除的自定义主题。", parent=self)
            return
        spec = theme_specs(include_auto=False).get(theme_id)
        if spec is None:
            return
        if spec.built_in:
            messagebox.showinfo("内置主题", "内置主题不能删除，可以导出后制作自己的变体。", parent=self)
            return
        if not messagebox.askyesno("删除主题", f"永久删除“{spec.name}（{theme_id}）”？", parent=self):
            return
        try:
            remove_custom_theme(theme_id)
        except Exception as exc:
            self._show_error_dialog(exc, traceback.format_exc())
            return
        self._refresh_theme_registry()

    def _open_theme_folder(self) -> None:
        try:
            os.startfile(str(custom_themes_dir()))
        except Exception as exc:
            self._show_error_dialog(exc, traceback.format_exc())

    def _on_close(self) -> None:
        if self._busy and not messagebox.askyesno(
            "任务正在运行", "关闭窗口会取消当前任务，仍要关闭吗？", parent=self
        ):
            return
        if not self._confirm_save_changes("关闭程序"):
            return
        self._cancel_event.set()
        self.destroy()


def run() -> None:
    MainWindow().mainloop()

