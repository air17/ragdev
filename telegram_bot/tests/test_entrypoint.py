from unittest.mock import AsyncMock

import pytest
from aiogram import Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.methods import SendMessage, SetMyCommands
from aiogram.types import Update
from sqlalchemy import create_engine, text

from telegram_bot.const import WELCOME_MESSAGE
from telegram_bot.main import setup_production_bot


@pytest.mark.asyncio
async def test_production_entrypoint_routes_start_and_id(tmp_path, monkeypatch):
    """Use the production router, migrations and middleware; fake Telegram's transport."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:offline")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    sent = []
    commands = []

    async def transport(self, bot, method, **kwargs):
        if isinstance(method, SetMyCommands):
            commands.extend(c.command for c in method.commands)
        elif isinstance(method, SendMessage):
            sent.append(method.text)
        else:
            pytest.fail(f"unexpected Telegram request: {type(method).__name__}")
        return True

    async def poll(dispatcher, bot, **kwargs):
        for number, content in enumerate(("/start", "/id"), start=1):
            update = Update.model_validate(
                {
                    "update_id": number,
                    "message": {
                        "message_id": number,
                        "date": 1700000000,
                        "from": {"id": 24, "is_bot": False, "first_name": "Test"},
                        "chat": {"id": 24, "type": "private"},
                        "text": content,
                    },
                },
                context={"bot": bot},
            )
            await dispatcher.feed_update(bot, update)

    monkeypatch.setattr(AiohttpSession, "make_request", transport)
    closed = AsyncMock()
    monkeypatch.setattr(AiohttpSession, "close", closed)
    monkeypatch.setattr(Dispatcher, "start_polling", poll)
    await setup_production_bot()
    assert "/start" in commands
    assert sent == [WELCOME_MESSAGE, "Your user ID is: <code>24</code>"]
    closed.assert_awaited_once()
    engine = create_engine(f"sqlite:///{tmp_path / 'production_bot.db'}")
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT user_id FROM users")).scalar_one() == 24
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_missing_secret_fails_before_creating_database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        await setup_production_bot()
    assert not list(tmp_path.iterdir())
