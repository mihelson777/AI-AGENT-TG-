# AI Agent System for Telegram (Crypto/Web3/TON)

Multi-agent system for managing Telegram crypto channels: automated content creation, commenting, and advertiser outreach.

## Architecture

```
Admin Bot (aiogram)  <-->  AI Agents  <-->  Telethon Userbot  <-->  Telegram
       |                      |
   Control Panel          LLM Providers (GPT-4o, Claude, Gemini, DeepSeek)
       |                      |
   SQLite DB  <----------  APScheduler
```

## Agents

| Agent | What it does | Schedule |
|-------|-------------|----------|
| **Content Creator** | Generates and publishes crypto posts to your channels | Every 4 hours |
| **Commenter** | Writes relevant comments on target channels' posts | Every 2 hours |
| **Ad Hunter** | Finds potential advertisers and sends outreach DMs | Twice daily (10:00, 16:00) |

## Safety

- Random delays between all actions (configurable)
- Daily limits per action type (posts, comments, DMs)
- FloodWait auto-handling with exponential backoff
- Night mode pause (00:00-08:00 by default)
- Typing simulation before sending messages

## Quick Start

### 1. Install dependencies

```bash
cd "AI AGENT (TG)"
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
```

### 2. Create a Telegram bot

1. Open [@BotFather](https://t.me/BotFather), send `/newbot`
2. Copy the bot token

### 3. Get Telegram API credentials

1. Go to [my.telegram.org](https://my.telegram.org)
2. Create an application
3. Copy `api_id` and `api_hash`

### 4. Get LLM API keys

Get at least one:

| Provider | Get key at | Model |
|----------|-----------|-------|
| OpenAI | [platform.openai.com](https://platform.openai.com/api-keys) | GPT-4o |
| Anthropic | [console.anthropic.com](https://console.anthropic.com/) | Claude 3.5 Sonnet |
| Google AI | [aistudio.google.com](https://aistudio.google.com/apikey) | Gemini 2.0 Flash |
| DeepSeek | [platform.deepseek.com](https://platform.deepseek.com/) | DeepSeek V3 |

### 5. Configure

```bash
copy .env.example .env
```

Edit `.env`:

```env
BOT_TOKEN=123456:ABC-DEF...
ADMIN_USER_ID=your_telegram_user_id
TG_API_ID=12345678
TG_API_HASH=abcdef...
TG_PHONE=+79001234567
OPENAI_API_KEY=sk-...
MY_CHANNELS=@yourchannel
TARGET_CHANNELS=@target1,@target2
```

### 6. Run

```bash
python -m bot.main
```

On first run, Telethon will ask for your phone code to create a session.

## Admin Commands

| Command | Description |
|---------|-------------|
| `/admin` | Control panel with inline buttons |
| `/status` | Agents status and today's stats |
| `/post` | Generate and publish a post now |
| `/draft` | Generate a draft for review |
| `/channels` | List managed channels |
| `/addchannel @ch` | Add a channel |
| `/targets` | List target channels |
| `/addtarget @ch` | Add a target channel |
| `/ads` | Advertisers CRM |
| `/logs` | Recent agent activity |
| `/schedule` | View scheduler jobs |
| `/pause [agent]` | Pause all or specific agent |
| `/resume [agent]` | Resume all or specific agent |

## Project Structure

```
bot/
  main.py              -- entry point (admin bot + userbot + scheduler)
  config.py            -- all configuration from .env
  admin/
    handlers.py        -- admin bot commands and callbacks
    keyboards.py       -- inline keyboards for control panel
  agents/
    base_agent.py      -- base class (LLM integration, logging)
    content_creator.py -- crypto post generation and publishing
    commenter.py       -- channel monitoring and commenting
    ad_hunter.py       -- advertiser discovery and outreach
  userbot/
    client.py          -- Telethon session management
    actions.py         -- post, comment, DM, search channels
    safety.py          -- rate limits, delays, flood-wait handling
  scheduler/
    scheduler.py       -- APScheduler job definitions
  services/
    base.py            -- abstract LLM provider
    openai_service.py  -- GPT-4o
    claude_service.py  -- Claude 3.5 Sonnet
    gemini_service.py  -- Gemini 2.0 Flash
    deepseek_service.py -- DeepSeek V3
    factory.py         -- provider factory
  database/
    db.py              -- SQLite: channels, posts, comments, advertisers, logs
  handlers/            -- legacy chatbot handlers
  keyboards/           -- model selection keyboard
  middlewares/         -- rate limiting
```
