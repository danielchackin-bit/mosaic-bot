import aiosqlite
import os
import base64
import logging
from github import Github

DB_PATH = "bot.db"
GH_TOKEN = os.getenv("GH_TOKEN")
REPO_NAME = os.getenv("GITHUB_REPOSITORY")  # автоматически доступно в Actions
DB_FILE_IN_REPO = "bot.db"

logging.basicConfig(level=logging.INFO)

async def init_db():
    # Сначала пробуем скачать базу из репозитория
    if GH_TOKEN and REPO_NAME:
        try:
            g = Github(GH_TOKEN)
            repo = g.get_repo(REPO_NAME)
            contents = repo.get_contents(DB_FILE_IN_REPO)
            data = base64.b64decode(contents.content)
            with open(DB_PATH, "wb") as f:
                f.write(data)
            logging.info("База скачана из GitHub.")
        except Exception as e:
            logging.warning(f"База в GitHub не найдена или ошибка: {e}")

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance INTEGER DEFAULT 100,
                stars INTEGER DEFAULT 0,
                banned INTEGER DEFAULT 0,
                last_bonus TEXT,
                progress TEXT DEFAULT '{}'
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                description TEXT,
                content TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS manuals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS user_emojis (
                user_id INTEGER,
                emoji TEXT,
                emoji_id TEXT
            )
        """)
        await db.commit()
    await sync_db_to_github()

async def sync_db_to_github():
    """Сохраняет локальную базу обратно в репозиторий GitHub."""
    if not GH_TOKEN or not REPO_NAME:
        return
    try:
        with open(DB_PATH, "rb") as f:
            data = f.read()
        content = base64.b64encode(data).decode()
        g = Github(GH_TOKEN)
        repo = g.get_repo(REPO_NAME)
        try:
            contents = repo.get_contents(DB_FILE_IN_REPO)
            repo.update_file(
                DB_FILE_IN_REPO,
                "Auto-update database",
                content,
                contents.sha
            )
            logging.info("База обновлена в GitHub.")
        except Exception:
            repo.create_file(
                DB_FILE_IN_REPO,
                "Create database",
                content
            )
            logging.info("База создана в GitHub.")
    except Exception as e:
        logging.error(f"Ошибка синхронизации с GitHub: {e}")

async def get_user(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        if not row:
            await db.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
            await db.commit()
            cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            row = await cur.fetchone()
        return row

async def update_balance(user_id, amount):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
        await db.commit()
    await sync_db_to_github()

async def update_stars(user_id, amount):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET stars = stars + ? WHERE user_id=?", (amount, user_id))
        await db.commit()
    await sync_db_to_github()

async def ban_user(user_id, banned=1):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET banned=? WHERE user_id=?", (banned, user_id))
        await db.commit()
    await sync_db_to_github()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id FROM users")
        return [r[0] for r in await cur.fetchall()]

async def add_course(title, description, content):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO courses (title, description, content) VALUES (?, ?, ?)",
                         (title, description, content))
        await db.commit()
    await sync_db_to_github()

async def get_courses():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, title, description FROM courses")
        return await cur.fetchall()

async def get_course(course_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT title, content FROM courses WHERE id=?", (course_id,))
        return await cur.fetchone()

async def add_manual(title, content):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO manuals (title, content) VALUES (?, ?)", (title, content))
        await db.commit()
    await sync_db_to_github()

async def get_manuals():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, title FROM manuals")
        return await cur.fetchall()

async def get_manual(manual_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT title, content FROM manuals WHERE id=?", (manual_id,))
        return await cur.fetchone()

async def save_emoji(user_id, emoji, emoji_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO user_emojis (user_id, emoji, emoji_id) VALUES (?, ?, ?)",
                         (user_id, emoji, emoji_id))
        await db.commit()
    await sync_db_to_github()

async def get_user_emojis(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT emoji, emoji_id FROM user_emojis WHERE user_id=?", (user_id,))
        return await cur.fetchall()
