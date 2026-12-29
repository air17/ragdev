import logging
import os
import pickle
import uuid
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from chat.types import Message, SessionData, SessionMeta, SessionSummary

logger: logging.Logger = logging.getLogger(__name__)


def _now() -> str:
    """Return the current UTC time in ISO 8601 format with Z suffix."""
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


class ChatSessionManager:
    """Manages chat sessions stored as trusted local pickle files on disk."""

    def __init__(
        self, sessions_dir: str = "sessions", session_id: str | None = None
    ) -> None:
        self.dir: Path = Path(sessions_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

        self.active_session: str | None = session_id
        meta: SessionMeta = self.load_full(session_id)["meta"] if session_id else {}
        self.project_dir = meta.get("project_dir")
        self.project_prompt = meta.get("project_prompt")
        self.submodules = meta.get("submodules", ())
        self.repo_url = meta.get("repo_url")

    def _active_id(self) -> str:
        if self.active_session is None:
            raise FileNotFoundError("No active session")
        return self.active_session

    def _path(self, sid: str) -> Path:
        """Return the file path for a given session ID."""
        return self.dir / f"{sid}.pickle"

    @staticmethod
    def _write(path: Path, data: SessionData) -> None:
        """Write data to disk atomically."""
        temp_path: Path | None = None
        try:
            # Write beside the target so replacement stays on one filesystem.
            with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temp_path = Path(temp.name)
                pickle.dump(data, temp)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_path, path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def create_session(
        self,
        initial: list[Message] | None = None,
        session_id: str | None = None,
        project_dir: str | None = None,
        project_prompt: str | None = None,
        submodules: tuple[str, ...] | None = None,
        repo_url: str | None = None,
    ) -> str:
        """Create a new chat session with optional initial messages, and return its ID."""
        sid: str = session_id or str(uuid.uuid4())
        meta: SessionMeta = {
            "id": sid,
            "project_dir": project_dir,
            "project_prompt": project_prompt,
            "submodules": submodules or (),
            "repo_url": repo_url,
            "created_at": _now(),
            "updated_at": _now(),
        }
        payload: SessionData = {"meta": meta, "messages": initial or []}
        self._write(self._path(sid), payload)
        self.project_dir = project_dir
        self.project_prompt = project_prompt
        self.submodules = submodules or ()
        self.repo_url = repo_url
        self.active_session = sid
        return sid

    def list_sessions(self) -> list[SessionSummary]:
        """Return a list of available sessions with their metadata."""
        sessions: list[SessionSummary] = []
        for p in sorted(self.dir.glob("*.pickle")):
            try:
                data: SessionData = self.load_full(p.stem)
                meta: SessionMeta = data.get("meta", {})
                sessions.append(
                    {
                        "id": meta.get("id", p.stem),
                        "updated_at": meta.get("updated_at"),
                        "project_dir": meta.get("project_dir"),
                        "total_tokens": meta.get("total_tokens"),
                    }
                )
            except Exception:
                continue
        return sessions

    def load_full(self, sid: str) -> SessionData:
        """Load the full session data for a given ID."""
        p: Path = self._path(sid)
        if not p.exists():
            raise FileNotFoundError(sid)
        with p.open("rb") as f:
            return pickle.load(f)

    def get_messages(self) -> list[Message]:
        """Get the list of messages for the active session."""
        return self.load_full(self._active_id()).get("messages", [])

    def get_meta(self) -> SessionMeta:
        """Get the metadata for the active session."""
        return self.load_full(self._active_id()).get("meta", {})

    def append_messages(
        self, messages: list[Message], total_tokens: int | None = None
    ) -> None:
        """Append messages to the active session and update its timestamp."""
        p: Path = self._path(self._active_id())
        data: SessionData = self.load_full(self._active_id())
        data.setdefault("messages", []).extend(messages)
        data.setdefault("meta", {})["updated_at"] = _now()
        if total_tokens is not None:
            data["meta"]["total_tokens"] = total_tokens
        self._write(p, data)

    @classmethod
    def delete_session(
        cls, sessions_dir: str = "sessions", session_id: str = ""
    ) -> None:
        """Delete a session by its ID."""
        p: Path = Path(sessions_dir) / f"{session_id}.pickle"
        if p.exists():
            p.unlink()
        else:
            logger.warning(f"Session file {p} does not exist and cannot be deleted.")

    def fix_messages_after_interruption(self) -> None:
        """Cleans up all the messages after the last complete assistant message.

        A "complete" assistant message is one without ``tool_calls``.  Messages
        that contain ``tool_calls`` require subsequent tool-response messages; if
        those responses are absent (e.g. after a crash) the API returns 400.
        If no complete assistant message exists, all messages are cleared.
        """
        p: Path = self._path(self._active_id())
        data: SessionData = self.load_full(self._active_id())
        messages: list[Message] = data.get("messages", [])
        if not messages:
            return
        # Find the last assistant message that has no tool_calls (a final reply).
        last_assistant_index: int | None = None
        for i in range(len(messages) - 1, -1, -1):
            msg = messages[i]
            if msg.get("role") == "assistant" and not msg.get("tool_calls"):
                last_assistant_index = i
                break
        if last_assistant_index == len(messages) - 1:
            return  # The existing transcript already ends with a complete reply.
        if last_assistant_index is None:
            # No complete assistant message found, clear all messages
            data["messages"] = []
        else:
            # Retain messages up to and including the last complete assistant message
            data["messages"] = messages[: last_assistant_index + 1]
        data.setdefault("meta", {})["updated_at"] = _now()
        self._write(p, data)
