from typing import Any, TypedDict

# A message is a value sent to the provider, not a TypedDict *class*.
# Provider-specific fields such as reasoning_content are retained.
Message = dict[str, Any]


class SessionMeta(TypedDict, total=False):
    id: str
    project_dir: str | None
    project_prompt: str | None
    repo_url: str | None
    submodules: tuple[str, ...]
    created_at: str
    updated_at: str
    total_tokens: int


class SessionData(TypedDict):
    meta: SessionMeta
    messages: list[Message]


class SessionSummary(TypedDict):
    id: str
    updated_at: str | None
    project_dir: str | None
    total_tokens: int | None
