# ragdev

A Telegram bot for asking questions about local Git checkouts. Select a project and ask, for example, “Where does this function get called?” The assistant can search with ripgrep, open matching files and cite the code in its answer. The active bot uses no vector index or embedding service.

## Quick start

Use Python 3.12 or 3.13 on Linux, plus Git and the **ripgrep executable** (`rg`). The Python wrapper alone does not install it.

```bash
git clone https://github.com/air17/ragdev.git
cd ragdev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/bot.txt
cp .env.example .env
```

Set `TELEGRAM_BOT_TOKEN` and `DEEPSEEK_API_KEY` in `.env`; optionally set `DEEPSEEK_BASE_URL` for a compatible endpoint. Existing process environment variables take precedence. Configure the path to **your own local checkout** in the project registry, then start polling:

```bash
python -m telegram_bot.main
```

**Projects are not bundled.** The entries in [the registry](project_management/const.py) describe the original deployment. For a different codebase, add or adapt an entry: a command slug, local directory, project description, optional submodule names, and an optional link to the source browser. Do not point the bot at source code you are not allowed to share with the configured model provider.

In Telegram, send `/start`. New accounts are inactive; an existing superadmin can approve them with `/activate`. Select the project command shown by the bot and send a question. Use `/my_chats` to revisit a conversation, `/stop` to stop a response, or `/end_chat` to leave the current chat.

## How a question moves through the bot

1. **Telegram** ([router](telegram_bot/event_handler.py), [middleware](telegram_bot/middleware.py)) resolves the user and active chat. Only one generation per user may be in flight in a bot process.
2. **ChatAgent** sends the question and conversation history to DeepSeek. The standard tools are text search, directory listing and file reading. The model can ask for more context before responding; the default tool budget is 15 iterations. Search is lexical: excellent for exact symbols, not a semantic search across unrelated wording.
3. **Storage** is local: SQLite records users, roles and session metadata, while the message history is stored under `sessions/`. A replacement transcript is written to a temporary file before it replaces the previous one. On reopening a chat, a partial turn after the last complete reply is discarded.

This is a single-process bot. Keep the database and sessions directory together when backing up (stop the bot first or use SQLite's backup facilities). Only restore session files you trust: the existing format is Python pickle. The optional superadmin terminal executes under the bot's OS account; the selected directory is **not** a sandbox. Run the bot as an unprivileged user in an isolated environment, with access only to intended checkouts. The original middleware is fail-open when the permissions database is unavailable; this setup is not intended as a public multi-tenant boundary.

## Development

```bash
python -m pip install -r requirements/dev.txt
python -m ruff check .
python -m ruff format --check .
python -m pytest -q --disable-socket --allow-unix-socket
```

Tests do not need Telegram, DeepSeek or API keys. The integration test exercises the production setup, dispatcher, migrations and SQLite storage with the Telegram transport replaced. To install local commit and push hooks, run `python -m pip install pre-commit && pre-commit install`.

### Database migrations

Bot startup applies Alembic migrations. To inspect or update the SQLite database from the checkout:

```bash
python -m alembic current
python -m alembic upgrade head
```

Before upgrading a legacy v2 database, take a backup. Startup verifies the expected tables and columns, marks the matching baseline revision and applies later migrations. Do not stamp an unknown database as current.

### Legacy vector retrieval

[`rag/`](rag/) contains the deprecated Milvus/Gemini implementation. For a legacy installation use `python -m pip install -r requirements/legacy.txt`, and configure `MILVUS_ENDPOINT`, `MILVUS_TOKEN` and `GEMINI_API_KEY`. The top-level `requirements.txt` remains a full install for compatibility. Neither the vector dependencies nor their secrets are required by the Telegram bot.
