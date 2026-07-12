from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FriendlyError:
    title: str
    summary: str
    actions: tuple[str, ...]
    details: str


def describe_error(error: Exception, trace: str = "") -> FriendlyError:
    raw = str(error).strip() or error.__class__.__name__
    lowered = raw.casefold()
    title = "操作没有完成"
    summary = raw
    actions: tuple[str, ...] = ("查看下方技术详情后重试。",)

    if isinstance(error, (FileNotFoundError, PermissionError, OSError)):
        title = "文件读写失败"
        summary = raw
        actions = ("检查文件是否被其他程序占用。", "确认输出目录存在且拥有写入权限。")
    elif any(key in lowered for key in ("http 401", "unauthorized", "invalid api key", "api key")):
        title = "API Key 无效或未填写"
        summary = "模型服务拒绝了身份验证。"
        actions = ("打开左侧“AI 模型”，重新填写 API Key。", "确认 Key 属于当前 API 地址和账号。")
    elif any(key in lowered for key in ("http 403", "forbidden", "permission")):
        title = "账号没有模型权限"
        summary = "API Key 可以识别，但无权使用当前模型或接口。"
        actions = ("确认账号已开通该模型。", "换用有权限的模型配置方案。")
    elif any(key in lowered for key in ("http 404", "model_not_found", "model not found")):
        title = "接口地址或模型不存在"
        summary = "服务器没有找到当前接口或模型。"
        actions = ("检查 API 地址是否需要 /v1。", "核对模型名，或从已保存方案中切换。")
    elif any(key in lowered for key in ("http 429", "rate limit", "too many requests", "限流")):
        title = "请求过于频繁"
        summary = "模型服务正在限流，本次请求未完成。"
        actions = ("稍等 20～60 秒后重试。", "降低同时生成的主题数量。")
    elif any(key in lowered for key in ("quota", "insufficient", "balance", "余额", "额度")):
        title = "账号额度不足"
        summary = "模型账号余额、额度或账单状态不允许继续请求。"
        actions = ("检查模型服务控制台的余额和账单。", "切换其他模型配置方案。")
    elif any(key in lowered for key in ("timeout", "timed out", "超时")):
        title = "模型响应超时"
        summary = "网络或高强度推理耗时超过当前等待时间。"
        actions = ("降低推理强度或最大输出 tokens。", "检查代理和网络后重试。")
    elif any(key in lowered for key in ("ssl", "certificate", "证书")):
        title = "HTTPS 证书校验失败"
        summary = "无法安全连接当前 API 地址。"
        actions = ("确认电脑时间正确。", "检查代理、企业证书或 API 地址。")
    elif "必须使用 https" in lowered or "保护 api key" in lowered:
        title = "API 地址不安全"
        summary = "带 API Key 的远程模型服务必须使用 HTTPS 加密连接。"
        actions = ("把 API 地址改为 https:// 开头。", "只有 localhost/127.0.0.1 本地服务可以使用 HTTP。")
    elif any(key in lowered for key in ("无法连接", "connection", "dns", "name resolution")):
        title = "无法连接模型服务"
        summary = "程序没有建立到 API 地址的网络连接。"
        actions = ("检查 API 地址、网络和代理。", "先在“AI 模型”窗口点击测试连接。")
    elif any(key in lowered for key in ("http 400", "unsupported parameter", "unknown parameter")):
        title = "协议或参数不匹配"
        summary = "服务器不接受当前协议发送的参数。"
        actions = ("切换 OpenAI Responses、Chat Completions 或通用兼容协议。", "确认模型支持当前推理模式。")
    elif any(key in lowered for key in ("校验错误", "校验警告", "致命校验", "严格发布标准", "span leaf", "<section")):
        title = "公众号 HTML 校验未通过"
        summary = "模型返回了内容，但仍存在公众号不兼容结构。"
        actions = ("保持“自动修复”开启后重试。", "尝试完整 Skill 提示词或能力更强的模型。")
    details = f"{error.__class__.__name__}: {raw}"
    if trace.strip():
        details += "\n\n" + trace.strip()
    return FriendlyError(title, summary, actions, details)

