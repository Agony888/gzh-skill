from __future__ import annotations

import argparse
import sys

from gzh_app import __version__


def self_test() -> int:
    import httpx
    import markdown
    import pypdf

    from gzh_app.generator import _load_validator, extract_section_html
    from gzh_app.resources import THEMES, build_skill_context, preview_template

    assert extract_section_html("```html\n<section><p>x</p></section>\n```").startswith("<section")
    for theme_id in THEMES:
        if theme_id != "auto":
            assert len(build_skill_context(theme_id)) > 20_000
    assert "<!--GZH_CONTENT-->" in preview_template()
    validate = _load_validator()
    errors, warnings, leaf_count = validate(
        '<section><p><span leaf="">正文。</span></p></section>', "<self-test>"
    )
    assert not errors and not warnings and leaf_count == 1
    assert pypdf.__version__
    assert httpx.__version__ and markdown.__version__
    message = f"GzhDesignPublisher {__version__} self-test OK"
    # PyInstaller 的 --windowed 模式没有 stdout；直接 print 会触发隐藏的
    # 异常对话框，使自动化自检看起来像是一直卡住。
    if sys.stdout is not None:
        print(message)
    return 0


def ui_smoke_test() -> int:
    from gzh_app.ui import MainWindow

    window = MainWindow()
    window.withdraw()
    try:
        window.update_idletasks()
        assert f"v{__version__}" in window.title()
        assert max(row.winfo_reqwidth() for row in window._format_rows) < 560
        window._set_document_text("正文")
        window.editor.tag_add("sel", "1.0", "end")
        window._format_bold()
        assert window._article_text() == "**正文**"
        window._undo_editor()
        assert window._article_text() == "正文"
        window._refresh_editor()
        assert "正文" in window.preview.get("1.0", "end-1c")
        browser_preview = window._write_markdown_browser_preview("# 正文\n\n| A | B |\n|---|---|\n|1|2|")
        assert "<table>" in browser_preview.read_text(encoding="utf-8")
        assert {"editor", "generate", "themes", "logs"}.issubset(window.pages)
        window._open_model_dialog()
        assert window._model_dialog.winfo_exists()
        window._model_dialog.destroy()
        window._show_error_dialog(RuntimeError("HTTP 429 rate limit"), "")
        assert window._error_dialog.winfo_exists()
        window._error_dialog.destroy()
    finally:
        window.destroy()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--ui-smoke-test", action="store_true")
    args, _ = parser.parse_known_args()
    if args.self_test or args.ui_smoke_test:
        try:
            return ui_smoke_test() if args.ui_smoke_test else self_test()
        except Exception:
            # 窗口版程序不能让异常冒泡到 PyInstaller 的模态错误框；
            # 自动化验证以非零退出码判断失败，源码运行时仍输出堆栈。
            if sys.stderr is not None:
                import traceback

                traceback.print_exc()
            return 1
    from gzh_app.ui import run

    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

