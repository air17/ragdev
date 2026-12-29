from functools import lru_cache
from typing import Literal

from openai import OpenAI
from openai.types.chat import (
    ChatCompletionUserMessageParam,
    ChatCompletionSystemMessageParam,
)

from config import DEEPSEEK_BASE_URL, get_env_variable


@lru_cache(maxsize=1)
def get_deepseek_client() -> OpenAI:
    return OpenAI(
        api_key=get_env_variable("DEEPSEEK_API_KEY"), base_url=DEEPSEEK_BASE_URL
    )


def query_deepseek(
    query: str,
    model: Literal["deepseek-v4-flash", "deepseek-v4-pro"] = "deepseek-v4-flash",
    system_prompt: str | None = None,
    thinking: bool = True,
) -> str:
    messages: list = []
    if system_prompt:
        messages.append(
            ChatCompletionSystemMessageParam(content=system_prompt, role="system")
        )
    messages.append(ChatCompletionUserMessageParam(content=query, role="user"))
    thinking_type = "enabled" if thinking else "disabled"
    return (
        get_deepseek_client()
        .chat.completions.create(
            model=model,
            messages=messages,
            extra_body={"thinking": {"type": thinking_type}},
        )
        .choices[0]
        .message.content
    )
