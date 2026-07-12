from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from .api_client import (
    PROTOCOL_DEEPSEEK,
    PROTOCOL_OPENAI_CHAT,
    PROTOCOL_OPENAI_COMPAT,
    PROTOCOL_OPENAI_RESPONSES,
)
from .resources import settings_dir


VALID_PROTOCOLS = {
    PROTOCOL_OPENAI_RESPONSES,
    PROTOCOL_OPENAI_CHAT,
    PROTOCOL_DEEPSEEK,
    PROTOCOL_OPENAI_COMPAT,
}


@dataclass(frozen=True, slots=True)
class ModelProfile:
    name: str
    protocol: str
    base_url: str
    model: str
    reasoning: str = ""
    deepseek_thinking: str = "enabled_high"
    max_output_tokens: int = 32768
    timeout: int = 300

    @classmethod
    def from_dict(cls, value: dict) -> "ModelProfile":
        protocol = str(value.get("protocol", PROTOCOL_OPENAI_RESPONSES))
        if protocol not in VALID_PROTOCOLS:
            protocol = PROTOCOL_OPENAI_RESPONSES
        return cls(
            name=str(value.get("name", "未命名方案")).strip() or "未命名方案",
            protocol=protocol,
            base_url=str(value.get("base_url", "")).strip(),
            model=str(value.get("model", "")).strip(),
            reasoning=str(value.get("reasoning", "")).strip(),
            deepseek_thinking=str(value.get("deepseek_thinking", "enabled_high")).strip(),
            max_output_tokens=max(256, int(value.get("max_output_tokens", 32768))),
            timeout=min(1800, max(10, int(value.get("timeout", 300)))),
        )


DEFAULT_PROFILES = [
    ModelProfile(
        "OpenAI 日常排版",
        PROTOCOL_OPENAI_RESPONSES,
        "https://api.openai.com/v1",
        "gpt-5.4-mini",
        "medium",
    ),
    ModelProfile(
        "DeepSeek 高思考",
        PROTOCOL_DEEPSEEK,
        "https://api.deepseek.com",
        "deepseek-v4-flash",
        "high",
        "enabled_high",
    ),
    ModelProfile(
        "本地 OpenAI 兼容",
        PROTOCOL_OPENAI_COMPAT,
        "http://localhost:11434/v1",
        "自定义模型名",
    ),
]


def profiles_path():
    return settings_dir() / "model_profiles.json"


def load_profiles() -> list[ModelProfile]:
    path = profiles_path()
    if not path.exists():
        return list(DEFAULT_PROFILES)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        profiles = [ModelProfile.from_dict(item) for item in raw if isinstance(item, dict)]
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return list(DEFAULT_PROFILES)
    return profiles or list(DEFAULT_PROFILES)


def save_profiles(profiles: list[ModelProfile]) -> None:
    path = profiles_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps([asdict(profile) for profile in profiles], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def upsert_profile(profile: ModelProfile) -> list[ModelProfile]:
    profiles = load_profiles()
    for index, existing in enumerate(profiles):
        if existing.name.casefold() == profile.name.casefold():
            profiles[index] = profile
            break
    else:
        profiles.append(profile)
    save_profiles(profiles)
    return profiles


def delete_profile(name: str) -> list[ModelProfile]:
    profiles = [profile for profile in load_profiles() if profile.name.casefold() != name.casefold()]
    save_profiles(profiles)
    return profiles

