"""Own Qwen custom-provider reasoning mapping and final override precedence."""

from typing import Any


QWEN_REASONING_EFFORT_MAP = {
    "minimal": "low", "low": "low", "medium": "medium",
    "high": "high", "xhigh": "high",
}


def qwen_chat_template_extras(
    reasoning_config, *, include_effort: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Translate explicit reasoning choices without changing the input."""
    if not isinstance(reasoning_config, dict) or not reasoning_config:
        return {}, {}
    effort = reasoning_config.get("effort")
    effort = effort.strip().lower() if isinstance(effort, str) else None
    enabled = reasoning_config.get("enabled")
    top_level = {}
    if enabled is False or effort == "none":
        thinking = False
    elif effort in QWEN_REASONING_EFFORT_MAP:
        thinking = True
        if include_effort:
            top_level["reasoning_effort"] = QWEN_REASONING_EFFORT_MAP[effort]
    elif enabled is True:
        thinking = True
    else:
        return {}, {}
    return {"chat_template_kwargs": {"enable_thinking": thinking}}, top_level


def apply_custom_thinking_overlay(
    api_kwargs: dict[str, Any], reasoning_config, *, include_effort: bool = False,
) -> None:
    """Overlay dynamic fields after shallow overrides; copy nested input values."""
    extra, top_level = qwen_chat_template_extras(
        reasoning_config, include_effort=include_effort,
    )
    if not extra:
        return
    assembled = api_kwargs.get("extra_body")
    body = dict(assembled) if isinstance(assembled, dict) else {}
    surviving = body.get("chat_template_kwargs")
    template = dict(surviving) if isinstance(surviving, dict) else {}
    dynamic = extra["chat_template_kwargs"]
    template.update(dynamic)
    body["chat_template_kwargs"] = template
    api_kwargs["extra_body"] = body
    if include_effort:
        if dynamic["enable_thinking"] is False:
            api_kwargs.pop("reasoning_effort", None)
        else:
            api_kwargs.update(top_level)
