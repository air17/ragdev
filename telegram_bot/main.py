import asyncio
import logging
from contextlib import AsyncExitStack

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import config
from project_management.const import PROJECTS
from telegram_bot.const import BotConstants
from telegram_bot.db import (
    AsyncUserDatabase,
)
from telegram_bot.event_handler import BotEventHandler
from telegram_bot.middleware import DatabaseMiddleware
from telegram_bot.tasks import (
    end_inactive_sessions_task,
    clear_empty_sessions_task,
    pull_all_repos_task,
)


BOT_COMMANDS: list[BotCommand] = [
    BotCommand(command="/start", description="Start a new chat session"),
    BotCommand(command="/help", description="Show help information"),
    BotCommand(command="/my_chats", description="List all your chat sessions"),
    BotCommand(command="/end_chat", description="End the current chat session"),
    BotCommand(command="/stop", description="Stop the current response"),
    BotCommand(command="/list_branches", description="List all branches"),
    BotCommand(command="/current_branch", description="Show current branch"),
    BotCommand(command="/pull_current_branch", description="Pull current branch"),
    BotCommand(command="/settings", description="Your settings"),
    BotCommand(command="/admin", description="Admin panel"),
    BotCommand(command="/id", description="Get your user ID"),
]


def create_dispatcher(db: AsyncUserDatabase) -> Dispatcher:
    dp = Dispatcher()

    # Add middleware for auto-registration
    dp.message.middleware(
        DatabaseMiddleware(
            db,
            inactive_user_commands={"/start", "/help", "/id"},
            user_role_commands={
                "/start",
                "/help",
                "/my_chats",
                "/end_chat",
                "/settings",
                "/current_branch",
                "/list_branches",
                "/pull_current_branch",
                "/chat",
                "/stop",
            }.union({f"/{key}" for key in PROJECTS.keys()}),
        )
    )
    dp.callback_query.middleware(DatabaseMiddleware(db))
    dp.inline_query.middleware(DatabaseMiddleware(db))

    # Setup event handlers
    event_handler = BotEventHandler(db)
    dp.include_router(event_handler.router)

    return dp


def create_scheduler(db: AsyncUserDatabase, bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    # clean up old activity records daily
    scheduler.add_job(
        db.cleanup_old_activities,
        "interval",
        days=1,
        args=[BotConstants.DEFAULT_CLEANUP_DAYS],
    )
    # end inactive sessions after 30 minutes of inactivity
    scheduler.add_job(
        end_inactive_sessions_task,
        "interval",
        kwargs={"db": db, "bot": bot},
        minutes=1,
        max_instances=1,  # Prevent overlapping
        coalesce=True,  # If delayed, skip missed runs
        misfire_grace_time=30,  # How late is acceptable
    )
    # clear empty sessions every day
    scheduler.add_job(
        clear_empty_sessions_task,
        "interval",
        kwargs={"db": db},
        hours=12,
    )
    # pull all repos every 3 hours
    scheduler.add_job(
        pull_all_repos_task,
        "interval",
        hours=3,
        kwargs={"bot": bot, "db": db},
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )

    return scheduler


async def setup_production_bot() -> None:
    token = config.get_env_variable("TELEGRAM_BOT_TOKEN")
    config.get_env_variable("DEEPSEEK_API_KEY")
    async with AsyncExitStack() as cleanup:
        bot = Bot(token=token)
        cleanup.push_async_callback(bot.session.close)
        db = AsyncUserDatabase("production_bot.db")
        cleanup.callback(db.engine.dispose)
        await db.initialize()

        dispatcher = create_dispatcher(db)
        scheduler = create_scheduler(db, bot)
        await bot.set_my_commands(BOT_COMMANDS)
        scheduler.start()
        cleanup.push_async_callback(
            db.cleanup_old_activities, days=BotConstants.DEFAULT_CLEANUP_DAYS
        )
        cleanup.callback(scheduler.shutdown, wait=False)
        logging.getLogger(__name__).info("Bot starting")
        await dispatcher.start_polling(bot, close_bot_session=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(setup_production_bot())
