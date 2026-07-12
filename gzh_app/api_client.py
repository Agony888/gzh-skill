from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, replace
from urllib.parse import urlparse

import httpx


PROTOCOL_OPENAI_RESPONSES = "openai_responses"
PROTOCOL_OPENAI_CHAT = "openai_chat"
PROTOCOL_DEEPSEEK = "deepseek_chat"
PROTOCOL_OPENAI_COMPAT = "openai_compat"


@dataclass(slots=True)
class ApiConfig:
    protocol: str
    base_url: str
    api_key: str
    model: str
    reasoning_effort: str = ""
    deepseek_thinking: str = ""
    max_output_tokens: int = 32768
    timeout: int = 300


@dataclass(frozen=True, slots=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.total_tokens + other.total_tokens,
        )


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str
    usage: TokenUsage = TokenUsage()
    request_id: str = ""


class ApiError(RuntimeError):
    pass


class ApiRequestCancelled(ApiError):
    pass


def _endpoint(base_url: str, suffix: str) -> str:
    base = base_url.strip().rstrip("/")
    if not base:
        raise ApiError("API 地址不能为空。")
    if base.endswith(suffix):
        return base
    return base + suffix


def validate_api_address(base_url: str, api_key: str = "") -> str:
    value = base_url.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ApiError("API 地址必须是完整的 http:// 或 https:// URL。")
    if parsed.username or parsed.password:
        raise ApiError("API 地址不能包含用户名或密码。")
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if api_key.strip() and parsed.scheme != "https" and parsed.hostname.casefold() not in local_hosts:
        raise ApiError("为保护 API Key，非本机模型服务必须使用 HTTPS。")
    return value


async def _post_json_async(
    url: str,
    api_key: str,
    payload: dict,
    timeout: int,
    cancel_event: threading.Event | None,
) -> dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    timeout_value = max(5, int(timeout))
    request_timeout = httpx.Timeout(
        timeout_value,
        connect=min(20, timeout_value),
        read=min(60, timeout_value),
        write=min(30, timeout_value),
        pool=min(20, timeout_value),
    )
    async with httpx.AsyncClient(timeout=request_timeout, follow_redirects=False) as client:
        request_task = asyncio.create_task(client.post(url, headers=headers, json=payload))
        cancel_task: asyncio.Task | None = None
        if cancel_event is not None:
            cancel_task = asyncio.create_task(asyncio.to_thread(cancel_event.wait))
        try:
            if cancel_task is not None:
                done, _ = await asyncio.wait(
                    {request_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
                )
                if cancel_task in done and cancel_event is not None and cancel_event.is_set():
                    request_task.cancel()
                    try:
                        await request_task
                    except (asyncio.CancelledError, httpx.HTTPError):
                        pass
                    await client.aclose()
                    await asyncio.sleep(0)
                    raise ApiRequestCancelled("模型请求已取消。")
            response = await request_task
        finally:
            if cancel_task is not None:
                cancel_task.cancel()
        request_id = response.headers.get("x-request-id", "")
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ApiError("API 返回的不是有效 JSON。请检查协议和 API 地址。") from exc
        if response.is_error:
            detail = data.get("error", {}).get("message") if isinstance(data, dict) else ""
            detail = detail or response.text[:800]
            suffix = f"（request id: {request_id}）" if request_id else ""
            raise ApiError(f"API 返回 HTTP {response.status_code}：{detail}{suffix}")
        if not isinstance(data, dict):
            raise ApiError("API 返回的 JSON 不是对象。请检查协议。")
        if request_id:
            data["__gzh_request_id"] = request_id
        return data


def _post_json(
    url: str,
    api_key: str,
    payload: dict,
    timeout: int,
    cancel_event: threading.Event | None = None,
) -> dict:
    try:
        return asyncio.run(_post_json_async(url, api_key, payload, timeout, cancel_event))
    except ApiError:
        raise
    except httpx.TimeoutException as exc:
        raise ApiError("API 请求超时。可重试或提高超时时间。") from exc
    except httpx.ConnectError as exc:
        raise ApiError(f"无法连接 API：{exc}") from exc
    except httpx.HTTPError as exc:
        raise ApiError(f"API 网络请求失败：{exc}") from exc


def _responses_text(data: dict) -> str:
    direct = data.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct
    parts: list[str] = []
    for item in data.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict):
                continue
            value = content.get("text")
            if isinstance(value, str):
                parts.append(value)
    if not parts:
        raise ApiError("Responses API 返回中没有文本内容。")
    return "\n".join(parts)


def _chat_text(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ApiError("Chat Completions 返回中没有文本内容。") from exc
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
    raise ApiError("Chat Completions 返回了无法识别的内容格式。")


def _usage(data: dict) -> TokenUsage:
    raw = data.get("usage")
    if not isinstance(raw, dict):
        return TokenUsage()
    input_tokens = int(raw.get("input_tokens", raw.get("prompt_tokens", 0)) or 0)
    output_tokens = int(raw.get("output_tokens", raw.get("completion_tokens", 0)) or 0)
    total_tokens = int(raw.get("total_tokens", input_tokens + output_tokens) or 0)
    return TokenUsage(input_tokens, output_tokens, total_tokens)


def generate_with_usage(
    config: ApiConfig,
    system_prompt: str,
    user_prompt: str,
    cancel_event: threading.Event | None = None,
) -> ModelResponse:
    if not config.api_key.strip() and config.protocol != PROTOCOL_OPENAI_COMPAT:
        raise ApiError("请填写 API Key。")
    if not config.model.strip():
        raise ApiError("请填写模型名称。")
    validate_api_address(config.base_url, config.api_key)
    if cancel_event is not None and cancel_event.is_set():
        raise ApiRequestCancelled("模型请求已取消。")

    if config.protocol == PROTOCOL_OPENAI_RESPONSES:
        url = _endpoint(config.base_url, "/responses")
        payload = {
            "model": config.model.strip(),
            "instructions": system_prompt,
            "input": user_prompt,
            "max_output_tokens": max(16, int(config.max_output_tokens)),
        }
        if config.reasoning_effort:
            payload["reasoning"] = {"effort": config.reasoning_effort}
        data = _post_json(
            url,
            config.api_key.strip(),
            payload,
            config.timeout,
            cancel_event=cancel_event,
        )
        return ModelResponse(_responses_text(data), _usage(data), str(data.get("__gzh_request_id", "")))

    if config.protocol in {PROTOCOL_OPENAI_CHAT, PROTOCOL_DEEPSEEK, PROTOCOL_OPENAI_COMPAT}:
        url = _endpoint(config.base_url, "/chat/completions")
        payload = {
            "model": config.model.strip(),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
        }
        if config.protocol == PROTOCOL_OPENAI_CHAT:
            payload["max_completion_tokens"] = max(16, int(config.max_output_tokens))
        else:
            payload["max_tokens"] = max(16, int(config.max_output_tokens))
        if config.protocol == PROTOCOL_OPENAI_CHAT and config.reasoning_effort:
            payload["reasoning_effort"] = config.reasoning_effort
        if config.protocol == PROTOCOL_DEEPSEEK and config.deepseek_thinking:
            payload["thinking"] = {"type": config.deepseek_thinking}
            if config.deepseek_thinking == "enabled" and config.reasoning_effort in {"high", "max"}:
                payload["reasoning_effort"] = config.reasoning_effort
        data = _post_json(
            url,
            config.api_key.strip(),
            payload,
            config.timeout,
            cancel_event=cancel_event,
        )
        return ModelResponse(_chat_text(data), _usage(data), str(data.get("__gzh_request_id", "")))
    raise ApiError(f"未知 API 协议：{config.protocol}")


def generate_text(config: ApiConfig, system_prompt: str, user_prompt: str) -> str:
    return generate_with_usage(config, system_prompt, user_prompt).text


def test_connection(config: ApiConfig, cancel_event: threading.Event | None = None) -> ModelResponse:
    result = generate_with_usage(
        replace(config, max_output_tokens=32),
        "只返回 OK，不要解释。",
        "返回 OK",
        cancel_event=cancel_event,
    )
    return ModelResponse(result.text.strip()[:100], result.usage, result.request_id)

