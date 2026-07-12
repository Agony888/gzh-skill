from __future__ import annotations

import json

from .resources import settings_dir


DEFAULTS = {
    "protocol": "OpenAI Responses",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-5.4-mini",
    "reasoning": "medium",
    "deepseek_thinking": "enabled_high",
    "max_output_tokens": 32768,
    "request_timeout": 300,
    "prompt_mode": "compact",
    "theme": "auto",
    "output_dir": "",
    "author": "",
    "auto_repair": True,
    "auto_open": True,
    "comparison_themes": ["moyu-green", "graphite-minimal", "olive-journal"],
    "last_profile": "OpenAI 日常排版",
    "preview_visible": True,
}


def load_settings() -> dict:
    path = settings_dir() / "settings.json"
    if not path.exists():
        return dict(DEFAULTS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULTS)
    return {**DEFAULTS, **{key: value for key, value in data.items() if key in DEFAULTS}}


def save_settings(data: dict) -> None:
    # API keys are deliberately never accepted or persisted here.
    safe = {key: value for key, value in data.items() if key in DEFAULTS}
    (settings_dir() / "settings.json").write_text(
        json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8"
    )

