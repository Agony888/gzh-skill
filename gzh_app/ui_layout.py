from __future__ import annotations

import tkinter as tk
from tkinter import scrolledtext, ttk

from . import __version__


BG = "#F4F7F5"
PANEL = "#FFFFFF"
PRIMARY = "#0B6E4F"
TEXT = "#23332D"
MUTED = "#68766F"
BORDER = "#D4DFDA"


def _configure_styles(app) -> None:
    style = ttk.Style(app)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    app.configure(bg=BG)
    style.configure(".", font=("Microsoft YaHei UI", 10), foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("PageTitle.TLabel", font=("Microsoft YaHei UI", 18, "bold"), foreground="#123D2F")
    style.configure("PageHint.TLabel", foreground=MUTED)
    style.configure("Sidebar.TFrame", background="#103E31")
    style.configure("SidebarTitle.TLabel", background="#103E31", foreground="#FFFFFF", font=("Microsoft YaHei UI", 14, "bold"))
    style.configure("SidebarHint.TLabel", background="#103E31", foreground="#A8C8BB")
    style.configure("Nav.TButton", background="#103E31", foreground="#DDEBE5", borderwidth=0, anchor="w", padding=(16, 11))
    style.map("Nav.TButton", background=[("active", "#185742"), ("pressed", "#0B6E4F")], foreground=[("active", "#FFFFFF")])
    style.configure("NavActive.TButton", background="#0B6E4F", foreground="#FFFFFF", borderwidth=0, anchor="w", padding=(16, 11), font=("Microsoft YaHei UI", 10, "bold"))
    style.configure("TButton", background=PANEL, foreground=TEXT, bordercolor="#C8D5CF", padding=(10, 6))
    style.map("TButton", background=[("active", "#EAF4EF"), ("pressed", "#DCEDE5"), ("disabled", "#EEF1EF")], foreground=[("disabled", "#9BA6A1")])
    style.configure("Primary.TButton", background=PRIMARY, foreground="#FFFFFF", bordercolor=PRIMARY, padding=(14, 7), font=("Microsoft YaHei UI", 10, "bold"))
    style.map("Primary.TButton", background=[("active", "#12805D"), ("pressed", "#07553E"), ("disabled", "#A7BBB3")])
    style.configure("Danger.TButton", background="#FFF5F4", foreground="#A13B31", bordercolor="#E5C4C0")
    style.configure("Tool.TButton", padding=(8, 4), background=PANEL)
    style.configure("Card.TLabelframe", background=PANEL, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, relief="solid")
    style.configure("Card.TLabelframe.Label", background=BG, foreground="#173D30", font=("Microsoft YaHei UI", 10, "bold"))
    style.configure("TEntry", fieldbackground=PANEL, bordercolor="#C8D5CF")
    style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, bordercolor="#C8D5CF")
    style.map("TCombobox", fieldbackground=[("readonly", PANEL)])
    style.configure("TSpinbox", fieldbackground=PANEL, bordercolor="#C8D5CF")
    style.configure("TCheckbutton", background=BG, foreground=TEXT)
    style.map("TCheckbutton", background=[("active", BG)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, rowheight=30, bordercolor=BORDER)
    style.configure("Treeview.Heading", background="#EAF1ED", foreground="#244237", font=("Microsoft YaHei UI", 10, "bold"))
    style.configure("Status.TLabel", foreground=PRIMARY)


def _page_header(parent, title: str, hint: str):
    header = ttk.Frame(parent)
    header.pack(fill="x", pady=(0, 12))
    ttk.Label(header, text=title, style="PageTitle.TLabel").pack(anchor="w")
    ttk.Label(header, text=hint, style="PageHint.TLabel").pack(anchor="w", pady=(3, 0))


def _build_editor_page(app, page) -> None:
    _page_header(page, "文章编辑", "编辑 Markdown，右侧实时预览会在输入后自动刷新。")
    filebar = ttk.Frame(page)
    filebar.pack(fill="x", pady=(0, 8))
    ttk.Button(filebar, text="新建", command=app._new_document).pack(side="left")
    ttk.Button(filebar, text="打开文章…", command=app._choose_input).pack(side="left", padx=(6, 0))
    ttk.Button(filebar, text="保存 Markdown…", command=app._save_markdown).pack(side="left", padx=(6, 0))
    ttk.Button(filebar, text="Word 转 Markdown…", command=app._convert_word_to_markdown).pack(side="left", padx=(6, 0))
    ttk.Label(filebar, textvariable=app.editor_info_var, style="PageHint.TLabel").pack(side="right")

    paned = ttk.Panedwindow(page, orient="horizontal")
    paned.pack(fill="both", expand=True)
    app.editor_paned = paned
    editor_panel = ttk.Frame(paned, style="Panel.TFrame", padding=8)
    preview_panel = ttk.Frame(paned, style="Panel.TFrame", padding=8)
    paned.add(editor_panel, weight=2)
    paned.add(preview_panel, weight=1)

    def set_initial_split() -> None:
        total = paned.winfo_width()
        if total <= 1:
            app.after(100, set_initial_split)
            return
        target = max(560, int(total * 0.58))
        target = min(target, max(460, total - 300))
        paned.sashpos(0, target)

    app.after(150, set_initial_split)

    format_primary = ttk.Frame(editor_panel, style="Panel.TFrame")
    format_primary.pack(fill="x")
    format_secondary = ttk.Frame(editor_panel, style="Panel.TFrame")
    format_secondary.pack(fill="x", pady=(4, 0))
    format_tertiary = ttk.Frame(editor_panel, style="Panel.TFrame")
    format_tertiary.pack(fill="x", pady=(4, 0))
    format_quaternary = ttk.Frame(editor_panel, style="Panel.TFrame")
    format_quaternary.pack(fill="x", pady=(4, 7))
    app._format_rows = (format_primary, format_secondary, format_tertiary, format_quaternary)

    def tool(parent, label, command, width=None):
        button = ttk.Button(parent, text=label, command=command, style="Tool.TButton", width=width)
        button.pack(side="left", padx=(0, 5))

    tool(format_primary, "H1", lambda: app._apply_heading(1), 4)
    tool(format_primary, "H2", lambda: app._apply_heading(2), 4)
    tool(format_primary, "H3", lambda: app._apply_heading(3), 4)
    tool(format_primary, "加粗", app._format_bold)
    tool(format_primary, "斜体", app._format_italic)
    tool(format_primary, "下划线", app._format_underline)
    tool(format_secondary, "高亮", app._format_highlight)
    tool(format_secondary, "行内代码", app._format_inline_code)
    tool(format_secondary, "引用", app._format_quote)
    tool(format_secondary, "删除线", app._format_strikethrough)
    tool(format_tertiary, "无序列表", app._format_bullet_list)
    tool(format_tertiary, "有序列表", app._format_numbered_list)
    tool(format_tertiary, "代码块", app._format_code_block)
    tool(format_tertiary, "链接", app._insert_link_snippet)
    tool(format_quaternary, "图片", app._insert_image_snippet)
    tool(format_quaternary, "表格", app._insert_table_snippet)
    tool(format_quaternary, "撤销", app._undo_editor)
    tool(format_quaternary, "重做", app._redo_editor)

    app.editor = scrolledtext.ScrolledText(
        editor_panel,
        wrap="word",
        undo=True,
        maxundo=-1,
        font=("Microsoft YaHei UI", 11),
        background=PANEL,
        foreground="#1F2D28",
        insertbackground=PRIMARY,
        selectbackground="#CFE8DD",
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=PRIMARY,
        padx=10,
        pady=8,
    )
    app.editor.pack(fill="both", expand=True)

    preview_header = ttk.Frame(preview_panel, style="Panel.TFrame")
    preview_header.pack(fill="x", pady=(0, 7))
    ttk.Label(preview_header, text="实时预览", style="Panel.TLabel", font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
    ttk.Button(preview_header, text="完整预览", command=app._open_markdown_browser_preview).pack(side="right")
    ttk.Label(preview_header, text="本地渲染", style="Panel.TLabel", foreground=MUTED).pack(side="right", padx=(0, 7))
    app.preview = scrolledtext.ScrolledText(
        preview_panel,
        wrap="word",
        state="disabled",
        font=("Microsoft YaHei UI", 11),
        background="#FCFDFD",
        foreground=TEXT,
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=BORDER,
        padx=16,
        pady=14,
    )
    app.preview.pack(fill="both", expand=True)


def _build_generate_page(app, page, theme_labels: dict[str, str], prompt_modes: dict[str, str]) -> None:
    _page_header(page, "生成与主题", "生成单套公众号 HTML，或一次输出多套主题并打开对比总览。")
    model_card = ttk.LabelFrame(page, text="当前 AI 模型", padding=10, style="Card.TLabelframe")
    model_card.pack(fill="x", pady=(0, 10))
    ttk.Label(model_card, textvariable=app.model_summary_var, style="Panel.TLabel").pack(side="left")
    ttk.Button(model_card, text="配置 AI 模型…", command=app._open_model_dialog).pack(side="right")

    article_card = ttk.LabelFrame(page, text="输出设置", padding=10, style="Card.TLabelframe")
    article_card.pack(fill="x", pady=(0, 10))
    article_card.columnconfigure(1, weight=1)
    article_card.columnconfigure(3, weight=1)
    ttk.Label(article_card, text="源文件").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
    ttk.Entry(article_card, textvariable=app.input_var).grid(row=0, column=1, columnspan=3, sticky="ew", pady=4)
    ttk.Label(article_card, text="输出目录").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
    ttk.Entry(article_card, textvariable=app.output_var).grid(row=1, column=1, columnspan=2, sticky="ew", pady=4)
    ttk.Button(article_card, text="选择…", command=app._choose_output).grid(row=1, column=3, sticky="e", padx=(8, 0), pady=4)
    ttk.Label(article_card, text="单主题").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
    app.theme_combo = ttk.Combobox(article_card, textvariable=app.theme_var, values=list(theme_labels), state="readonly")
    app.theme_combo.grid(row=2, column=1, sticky="ew", pady=4)
    app.theme_combo.bind("<<ComboboxSelected>>", lambda _: app._schedule_editor_update())
    ttk.Label(article_card, text="提示词").grid(row=2, column=2, sticky="w", padx=(14, 8), pady=4)
    ttk.Combobox(article_card, textvariable=app.prompt_mode_var, values=list(prompt_modes), state="readonly").grid(row=2, column=3, sticky="ew", pady=4)
    ttk.Label(article_card, text="作者署名").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=4)
    ttk.Entry(article_card, textvariable=app.author_var).grid(row=3, column=1, columnspan=3, sticky="ew", pady=4)

    comparison = ttk.LabelFrame(page, text="一键多主题对比", padding=10, style="Card.TLabelframe")
    comparison.pack(fill="x", pady=(0, 10))
    ttk.Label(comparison, text="勾选要同时生成的主题；每个主题会产生一次模型请求。", style="PageHint.TLabel").pack(anchor="w")
    app.comparison_theme_frame = ttk.Frame(comparison)
    app.comparison_theme_frame.pack(fill="x", pady=(7, 0))

    options = ttk.Frame(page)
    options.pack(fill="x", pady=(0, 8))
    ttk.Checkbutton(options, text="校验失败时自动修复", variable=app.auto_repair_var).pack(side="left")
    ttk.Checkbutton(options, text="生成后打开预览", variable=app.auto_open_var).pack(side="left", padx=(18, 0))

    actions = ttk.Frame(page)
    actions.pack(fill="x")
    app.test_button = ttk.Button(actions, text="测试连接（会调用模型）", command=app._start_test)
    app.test_button.pack(side="left")
    app.generate_button = ttk.Button(actions, text="生成单主题", command=app._start_generate, style="Primary.TButton")
    app.generate_button.pack(side="left", padx=(7, 0))
    app.multi_generate_button = ttk.Button(actions, text="生成并对比所选主题", command=app._start_multi_generate)
    app.multi_generate_button.pack(side="left", padx=(7, 0))
    app.cancel_button = ttk.Button(actions, text="取消", command=app._cancel, state="disabled")
    app.cancel_button.pack(side="left", padx=(7, 0))
    app.open_button = ttk.Button(actions, text="打开上次结果", command=app._open_last, state="disabled")
    app.open_button.pack(side="left", padx=(7, 0))
    ttk.Label(actions, textvariable=app.status_var, style="Status.TLabel").pack(side="right")


def _build_theme_page(app, page) -> None:
    _page_header(page, "主题生态", "内置主题始终保留；可导入、导出和删除符合 gzh-design 规范的自定义主题组件库。")
    toolbar = ttk.Frame(page)
    toolbar.pack(fill="x", pady=(0, 8))
    ttk.Button(toolbar, text="导入主题包…", command=app._import_theme).pack(side="left")
    ttk.Button(toolbar, text="预览所选主题", command=app._preview_theme).pack(side="left", padx=(6, 0))
    ttk.Button(toolbar, text="导出所选…", command=app._export_theme).pack(side="left", padx=(6, 0))
    ttk.Button(toolbar, text="删除自定义主题", command=app._delete_theme, style="Danger.TButton").pack(side="left", padx=(6, 0))
    ttk.Button(toolbar, text="打开主题目录", command=app._open_theme_folder).pack(side="left", padx=(6, 0))
    ttk.Button(toolbar, text="刷新", command=app._refresh_theme_registry).pack(side="left", padx=(6, 0))
    columns = ("name", "id", "type", "file")
    app.theme_tree = ttk.Treeview(page, columns=columns, show="headings", selectmode="browse")
    app.theme_tree.heading("name", text="主题名称")
    app.theme_tree.heading("id", text="主题 ID")
    app.theme_tree.heading("type", text="来源")
    app.theme_tree.heading("file", text="组件库文件")
    app.theme_tree.column("name", width=180)
    app.theme_tree.column("id", width=180)
    app.theme_tree.column("type", width=90, anchor="center")
    app.theme_tree.column("file", width=420)
    app.theme_tree.pack(fill="both", expand=True)
    app.theme_tree.bind("<Double-1>", lambda _: app._preview_theme())
    ttk.Label(
        page,
        text="导入时会执行结构检查与 component_lint；双击主题可查看完整组件画廊。",
        style="PageHint.TLabel",
    ).pack(anchor="w", pady=(8, 0))


def _build_log_page(app, page) -> None:
    _page_header(page, "运行日志", "生成进度、自动修复和技术诊断会记录在这里。")
    app.log = scrolledtext.ScrolledText(
        page,
        wrap="word",
        state="disabled",
        font=("Consolas", 9),
        background=PANEL,
        foreground="#26352F",
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=BORDER,
        padx=10,
        pady=8,
    )
    app.log.pack(fill="both", expand=True)


def build_main_ui(app, theme_labels: dict[str, str], prompt_modes: dict[str, str]) -> None:
    _configure_styles(app)
    root = ttk.Frame(app)
    root.pack(fill="both", expand=True)
    sidebar = ttk.Frame(root, style="Sidebar.TFrame", width=188)
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)
    ttk.Label(sidebar, text="公众号 AI 排版器", style="SidebarTitle.TLabel").pack(anchor="w", padx=16, pady=(22, 3))
    ttk.Label(sidebar, text=f"gzh-design v{__version__}", style="SidebarHint.TLabel").pack(anchor="w", padx=16, pady=(0, 18))

    content = ttk.Frame(root, padding=(18, 14))
    content.pack(side="left", fill="both", expand=True)
    app.page_host = ttk.Frame(content)
    app.page_host.pack(fill="both", expand=True)
    app.pages = {}
    app.nav_buttons = {}

    for key in ("editor", "generate", "themes", "logs"):
        frame = ttk.Frame(app.page_host)
        frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        app.pages[key] = frame

    nav_items = (
        ("editor", "✎  文章编辑"),
        ("generate", "✦  生成与主题"),
        ("model", "⚙  AI 模型"),
        ("themes", "◈  主题生态"),
        ("logs", "☰  运行日志"),
    )
    for key, label in nav_items:
        command = app._open_model_dialog if key == "model" else lambda page_key=key: app._show_page(page_key)
        button = ttk.Button(sidebar, text=label, command=command, style="Nav.TButton")
        button.pack(fill="x", padx=8, pady=2)
        app.nav_buttons[key] = button
    ttk.Label(sidebar, text="API Key 不落盘", style="SidebarHint.TLabel").pack(side="bottom", anchor="w", padx=16, pady=16)

    _build_editor_page(app, app.pages["editor"])
    _build_generate_page(app, app.pages["generate"], theme_labels, prompt_modes)
    _build_theme_page(app, app.pages["themes"])
    _build_log_page(app, app.pages["logs"])
    app._show_page("editor")

