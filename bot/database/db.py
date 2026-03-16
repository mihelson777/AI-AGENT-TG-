import aiosqlite
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "bot.db"

_SCHEMA = """
-- Legacy chatbot tables
CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    model_id   TEXT    NOT NULL DEFAULT 'gpt-4o',
    created_at REAL   NOT NULL DEFAULT (strftime('%s','now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    role       TEXT    NOT NULL CHECK(role IN ('user','assistant','system')),
    content    TEXT    NOT NULL,
    model_id   TEXT,
    created_at REAL   NOT NULL DEFAULT (strftime('%s','now')),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);
CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, created_at DESC);

-- Agent system tables
CREATE TABLE IF NOT EXISTS channels (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id        INTEGER UNIQUE,
    username       TEXT    NOT NULL,
    title          TEXT    NOT NULL DEFAULT '',
    description    TEXT    NOT NULL DEFAULT '',
    tone           TEXT    NOT NULL DEFAULT 'informative, expert',
    post_frequency TEXT    NOT NULL DEFAULT 'every 4 hours',
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     REAL    NOT NULL DEFAULT (strftime('%s','now'))
);

CREATE TABLE IF NOT EXISTS target_channels (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id      INTEGER UNIQUE,
    username     TEXT    NOT NULL,
    priority     INTEGER NOT NULL DEFAULT 1,
    last_checked REAL    NOT NULL DEFAULT 0,
    is_active    INTEGER NOT NULL DEFAULT 1,
    created_at   REAL    NOT NULL DEFAULT (strftime('%s','now'))
);

CREATE TABLE IF NOT EXISTS posts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id   INTEGER NOT NULL,
    content      TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','scheduled','published','failed')),
    model_id     TEXT,
    scheduled_at REAL,
    published_at REAL,
    created_at   REAL    NOT NULL DEFAULT (strftime('%s','now')),
    FOREIGN KEY (channel_id) REFERENCES channels(id)
);
CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status, scheduled_at);

CREATE TABLE IF NOT EXISTS comments (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    target_channel_id INTEGER NOT NULL,
    original_post     TEXT    NOT NULL DEFAULT '',
    content           TEXT    NOT NULL,
    model_id          TEXT,
    created_at        REAL    NOT NULL DEFAULT (strftime('%s','now')),
    FOREIGN KEY (target_channel_id) REFERENCES target_channels(id)
);

CREATE TABLE IF NOT EXISTS advertisers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER,
    username      TEXT    NOT NULL DEFAULT '',
    channel       TEXT    NOT NULL DEFAULT '',
    status        TEXT    NOT NULL DEFAULT 'found' CHECK(status IN ('found','contacted','replied','deal','rejected','ignored')),
    outreach_text TEXT    NOT NULL DEFAULT '',
    notes         TEXT    NOT NULL DEFAULT '',
    last_contact  REAL,
    created_at    REAL    NOT NULL DEFAULT (strftime('%s','now'))
);
CREATE INDEX IF NOT EXISTS idx_advertisers_status ON advertisers(status);

CREATE TABLE IF NOT EXISTS agent_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_name TEXT    NOT NULL,
    action     TEXT    NOT NULL,
    details    TEXT    NOT NULL DEFAULT '',
    success    INTEGER NOT NULL DEFAULT 1,
    created_at REAL    NOT NULL DEFAULT (strftime('%s','now'))
);
CREATE INDEX IF NOT EXISTS idx_agent_logs_time ON agent_logs(created_at DESC);

CREATE TABLE IF NOT EXISTS daily_counters (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date_key   TEXT    NOT NULL,
    counter    TEXT    NOT NULL,
    value      INTEGER NOT NULL DEFAULT 0,
    UNIQUE(date_key, counter)
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    coin_id     TEXT    UNIQUE,
    name        TEXT    NOT NULL,
    symbol      TEXT    DEFAULT '',
    category    TEXT    DEFAULT 'new_coin',
    description TEXT    DEFAULT '',
    data_json   TEXT    DEFAULT '{}',
    reviewed    INTEGER DEFAULT 0,
    posted      INTEGER DEFAULT 0,
    created_at  REAL    NOT NULL DEFAULT (strftime('%s','now'))
);
CREATE INDEX IF NOT EXISTS idx_projects_category ON projects(category, reviewed);
"""


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(_SCHEMA)
        await db.commit()


# ──────────────────────────────────────────────
# Legacy chatbot helpers
# ──────────────────────────────────────────────

async def _ensure_user(db: aiosqlite.Connection, user_id: int, default_model: str) -> None:
    await db.execute(
        "INSERT OR IGNORE INTO users (user_id, model_id) VALUES (?, ?)",
        (user_id, default_model),
    )


async def get_user_model(user_id: int, default_model: str = "gpt-4o") -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_user(db, user_id, default_model)
        await db.commit()
        cursor = await db.execute("SELECT model_id FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        return row[0] if row else default_model


async def set_user_model(user_id: int, model_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO users (user_id, model_id) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET model_id = excluded.model_id",
            (user_id, model_id),
        )
        await db.commit()


async def save_message(user_id: int, role: str, content: str, model_id: str | None = None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO messages (user_id, role, content, model_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, role, content, model_id, time.time()),
        )
        await db.commit()


async def get_history(user_id: int, limit: int = 20) -> list[dict[str, str]]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT role, content FROM ("
            "  SELECT role, content, created_at FROM messages "
            "  WHERE user_id = ? ORDER BY created_at DESC LIMIT ?"
            ") sub ORDER BY created_at ASC",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [{"role": r[0], "content": r[1]} for r in rows]


async def clear_history(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
        await db.commit()
        return cursor.rowcount


# ──────────────────────────────────────────────
# Channels
# ──────────────────────────────────────────────

async def add_channel(username: str, chat_id: int | None = None, title: str = "", description: str = "", tone: str = "informative, expert") -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT OR IGNORE INTO channels (username, chat_id, title, description, tone) VALUES (?, ?, ?, ?, ?)",
            (username, chat_id, title, description, tone),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def get_channels(active_only: bool = True) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM channels"
        if active_only:
            q += " WHERE is_active = 1"
        cursor = await db.execute(q)
        return [dict(r) for r in await cursor.fetchall()]


async def get_channel_by_username(username: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM channels WHERE username = ?", (username,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_channel(username: str, **kwargs) -> None:
    if not kwargs:
        return
    set_parts = ", ".join(f"{k} = ?" for k in kwargs)
    values = list(kwargs.values()) + [username]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE channels SET {set_parts} WHERE username = ?", values)
        await db.commit()


# ──────────────────────────────────────────────
# Target channels
# ──────────────────────────────────────────────

async def add_target_channel(username: str, chat_id: int | None = None, priority: int = 1) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT OR IGNORE INTO target_channels (username, chat_id, priority) VALUES (?, ?, ?)",
            (username, chat_id, priority),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def get_target_channels(active_only: bool = True) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM target_channels"
        if active_only:
            q += " WHERE is_active = 1"
        q += " ORDER BY priority DESC"
        cursor = await db.execute(q)
        return [dict(r) for r in await cursor.fetchall()]


async def update_target_last_checked(target_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE target_channels SET last_checked = ? WHERE id = ?",
            (time.time(), target_id),
        )
        await db.commit()


# ──────────────────────────────────────────────
# Posts
# ──────────────────────────────────────────────

async def save_post(channel_id: int, content: str, status: str = "draft", model_id: str | None = None, scheduled_at: float | None = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO posts (channel_id, content, status, model_id, scheduled_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (channel_id, content, status, model_id, scheduled_at, time.time()),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def update_post_status(post_id: int, status: str, published_at: float | None = None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        if published_at:
            await db.execute(
                "UPDATE posts SET status = ?, published_at = ? WHERE id = ?",
                (status, published_at, post_id),
            )
        else:
            await db.execute("UPDATE posts SET status = ? WHERE id = ?", (status, post_id))
        await db.commit()


async def get_posts(channel_id: int | None = None, status: str | None = None, limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM posts WHERE 1=1"
        params: list = []
        if channel_id is not None:
            q += " AND channel_id = ?"
            params.append(channel_id)
        if status is not None:
            q += " AND status = ?"
            params.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        cursor = await db.execute(q, params)
        return [dict(r) for r in await cursor.fetchall()]


async def get_recent_posts_content(channel_id: int, limit: int = 5) -> list[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT content FROM posts WHERE channel_id = ? AND status = 'published' ORDER BY published_at DESC LIMIT ?",
            (channel_id, limit),
        )
        return [r[0] for r in await cursor.fetchall()]


async def get_post_by_id(post_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM posts WHERE id = ?", (post_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_post_content(post_id: int, content: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE posts SET content = ? WHERE id = ?", (content, post_id))
        await db.commit()


async def get_pending_drafts(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT p.*, c.username as channel_username FROM posts p "
            "JOIN channels c ON p.channel_id = c.id "
            "WHERE p.status = 'draft' ORDER BY p.created_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in await cursor.fetchall()]


# ──────────────────────────────────────────────
# Comments
# ──────────────────────────────────────────────

async def save_comment(target_channel_id: int, original_post: str, content: str, model_id: str | None = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO comments (target_channel_id, original_post, content, model_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (target_channel_id, original_post, content, model_id, time.time()),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def get_comments_today() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        start_of_day = _start_of_day()
        cursor = await db.execute("SELECT COUNT(*) FROM comments WHERE created_at >= ?", (start_of_day,))
        row = await cursor.fetchone()
        return row[0] if row else 0


# ──────────────────────────────────────────────
# Advertisers
# ──────────────────────────────────────────────

async def add_advertiser(username: str, channel: str = "", user_id: int | None = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO advertisers (username, channel, user_id, created_at) VALUES (?, ?, ?, ?)",
            (username, channel, user_id, time.time()),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def get_advertisers(status: str | None = None, limit: int = 50) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM advertisers"
        params: list = []
        if status:
            q += " WHERE status = ?"
            params.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        cursor = await db.execute(q, params)
        return [dict(r) for r in await cursor.fetchall()]


async def update_advertiser_status(adv_id: int, status: str, outreach_text: str = "", notes: str = "") -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE advertisers SET status = ?, outreach_text = ?, notes = ?, last_contact = ? WHERE id = ?",
            (status, outreach_text, notes, time.time(), adv_id),
        )
        await db.commit()


async def get_dms_today() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        start_of_day = _start_of_day()
        cursor = await db.execute(
            "SELECT COUNT(*) FROM advertisers WHERE status = 'contacted' AND last_contact >= ?",
            (start_of_day,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0


# ──────────────────────────────────────────────
# Agent logs
# ──────────────────────────────────────────────

async def log_agent_action(agent_name: str, action: str, details: str = "", success: bool = True) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO agent_logs (agent_name, action, details, success, created_at) VALUES (?, ?, ?, ?, ?)",
            (agent_name, action, details, int(success), time.time()),
        )
        await db.commit()


async def get_agent_logs(limit: int = 20, agent_name: str | None = None) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM agent_logs"
        params: list = []
        if agent_name:
            q += " WHERE agent_name = ?"
            params.append(agent_name)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        cursor = await db.execute(q, params)
        return [dict(r) for r in await cursor.fetchall()]


async def get_posts_today() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        start_of_day = _start_of_day()
        cursor = await db.execute(
            "SELECT COUNT(*) FROM posts WHERE status = 'published' AND published_at >= ?",
            (start_of_day,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0


# ──────────────────────────────────────────────
# Daily counters
# ──────────────────────────────────────────────

def _today_key() -> str:
    import datetime
    return datetime.date.today().isoformat()


def _start_of_day() -> float:
    import datetime
    today = datetime.datetime.combine(datetime.date.today(), datetime.time.min)
    return today.timestamp()


async def increment_counter(counter: str) -> int:
    date_key = _today_key()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO daily_counters (date_key, counter, value) VALUES (?, ?, 1) "
            "ON CONFLICT(date_key, counter) DO UPDATE SET value = value + 1",
            (date_key, counter),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT value FROM daily_counters WHERE date_key = ? AND counter = ?",
            (date_key, counter),
        )
        row = await cursor.fetchone()
        return row[0] if row else 1


async def get_counter(counter: str) -> int:
    date_key = _today_key()
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT value FROM daily_counters WHERE date_key = ? AND counter = ?",
            (date_key, counter),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0


# ──────────────────────────────────────────────
# Projects (Alpha Scout)
# ──────────────────────────────────────────────

async def upsert_project(
    coin_id: str,
    name: str,
    symbol: str = "",
    category: str = "new_coin",
    description: str = "",
    data_json: str = "{}",
) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO projects (coin_id, name, symbol, category, description, data_json)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(coin_id) DO UPDATE SET
                   name = excluded.name,
                   symbol = excluded.symbol,
                   description = excluded.description,
                   data_json = excluded.data_json
            """,
            (coin_id, name, symbol, category, description, data_json),
        )
        await db.commit()
        return cursor.lastrowid or 0


async def get_unreviewed_projects(category: str | None = None, limit: int = 5) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM projects WHERE reviewed = 0"
        params: list = []
        if category:
            q += " AND category = ?"
            params.append(category)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        cursor = await db.execute(q, params)
        return [dict(r) for r in await cursor.fetchall()]


async def mark_project_reviewed(project_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE projects SET reviewed = 1 WHERE id = ?", (project_id,))
        await db.commit()


async def mark_project_posted(project_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE projects SET posted = 1, reviewed = 1 WHERE id = ?", (project_id,))
        await db.commit()


async def get_project_by_coin_id(coin_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM projects WHERE coin_id = ?", (coin_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_recent_projects(limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM projects ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cursor.fetchall()]
