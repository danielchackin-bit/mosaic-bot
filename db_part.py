import aiosqlite
import base64
import datetime
import logging
import os
from github import Github, Auth

DB_PATH = "bot.db"
DB_FILE_IN_REPO = "bot.db"
GH_TOKEN = os.getenv("GH_TOKEN")
REPO_NAME = os.getenv("GITHUB_REPOSITORY")

async def sync_db():
    if not GH_TOKEN or not REPO_NAME:
        return
    try:
        with open(DB_PATH, "rb") as f:
            data = f.read()
        if not data.startswith(b"SQLite format 3"):
            return
        content = base64.b64encode(data).decode()
        g = Github(auth=Auth.Token(GH_TOKEN))
        repo = g.get_repo(REPO_NAME)
        try:
            contents = repo.get_contents(DB_FILE_IN_REPO)
            repo.update_file(DB_FILE_IN_REPO, "Auto-update database", content, contents.sha)
        except Exception:
            repo.create_file(DB_FILE_IN_REPO, "Create database", content)
    except Exception as e:
        logging.error(f"Ошибка синхронизации: {e}")

async def init_db():
    if GH_TOKEN and REPO_NAME:
        try:
            g = Github(auth=Auth.Token(GH_TOKEN))
            repo = g.get_repo(REPO_NAME)
            contents = repo.get_contents(DB_FILE_IN_REPO)
            data = base64.b64decode(contents.content)
            if data.startswith(b"SQLite format 3"):
                with open(DB_PATH, "wb") as f:
                    f.write(data)
                logging.info("База скачана из GitHub.")
            else:
                logging.warning("Файл в GitHub не SQLite, игнорирую.")
        except Exception as e:
            logging.warning(f"База не найдена: {e}")

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT,
            balance INTEGER DEFAULT 100, stars INTEGER DEFAULT 0,
            banned INTEGER DEFAULT 0, last_bonus TEXT, progress TEXT DEFAULT '{}')""")
        await db.execute("""CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, description TEXT, content TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS manuals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, content TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_emojis (
            user_id INTEGER, emoji TEXT, emoji_id TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS star_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER,
            tx_id TEXT, status TEXT DEFAULT 'pending', created_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price INTEGER, rewards TEXT)""")
        await db.commit()

    manuals = await get_manuals()
    if not manuals:
        defaults = [
            ("Как пользоваться ботом", "1. /start — меню\n2. Выбирай раздел\n3. Следуй подсказкам"),
            ("Премиум-эмодзи", "1. /addemoji — перешли эмодзи\n2. /format — оформи текст"),
            ("Казино", "1. /bet 100 — рулетка\n2. /slots 100 — слоты\n3. /dice 100 — кубик\n4. /mines 100 — мины"),
            ("Кейсы", "1. Открой раздел Кейсы\n2. Выбери кейс\n3. Получи приз: монеты, звёзды, NFT"),
            ("Пополнение звёзд", "1. Нажми Пополнить звёздами\n2. Отправь звёзды @Arhederia\n3. Укажи сумму и ID\n4. Админ подтвердит"),
        ]
        for t, c in defaults:
            await add_manual(t, c)

    cases = await get_cases()
    if not cases:
        await add_case("Обычный кейс", 100, "coins:50:40,coins:100:30,coins:200:15,stars:1:10,nft:1:5")
        await add_case("Редкий кейс", 300, "coins:200:35,coins:500:30,stars:2:20,nft:1:10,nft:2:5")
        await add_case("Легендарный кейс", 1000, "coins:1000:30,stars:5:25,nft:1:25,nft:3:15,nft:5:5")
    await sync_db()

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
    await sync_db()

async def update_stars(user_id, amount):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET stars = stars + ? WHERE user_id=?", (amount, user_id))
        await db.commit()
    await sync_db()

async def ban_user(user_id, banned=1):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET banned=? WHERE user_id=?", (banned, user_id))
        await db.commit()
    await sync_db()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id FROM users")
        return [r[0] for r in await cur.fetchall()]

async def add_course(title, description, content):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO courses (title, description, content) VALUES (?, ?, ?)", (title, description, content))
        await db.commit()
    await sync_db()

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
    await sync_db()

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
        await db.execute("INSERT INTO user_emojis (user_id, emoji, emoji_id) VALUES (?, ?, ?)", (user_id, emoji, emoji_id))
        await db.commit()
    await sync_db()

async def get_user_emojis(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT emoji, emoji_id FROM user_emojis WHERE user_id=?", (user_id,))
        return await cur.fetchall()

async def add_star_request(user_id, amount, tx_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO star_requests (user_id, amount, tx_id, created_at) VALUES (?, ?, ?, ?)",
                         (user_id, amount, tx_id, datetime.datetime.now().isoformat()))
        await db.commit()
    await sync_db()

async def get_star_request(user_id, tx_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, status FROM star_requests WHERE user_id=? AND tx_id=?", (user_id, tx_id))
        return await cur.fetchone()

async def get_pending_star_requests():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, user_id, amount, tx_id FROM star_requests WHERE status='pending'")
        return await cur.fetchall()

async def set_star_request_status(req_id, status):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE star_requests SET status=? WHERE id=?", (status, req_id))
        await db.commit()
    await sync_db()

async def add_case(name, price, rewards):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO cases (name, price, rewards) VALUES (?, ?, ?)", (name, price, rewards))
        await db.commit()
    await sync_db()

async def get_cases():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, name, price, rewards FROM cases")
        return await cur.fetchall()
