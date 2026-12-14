import asyncio
import os
import logging
import random
import datetime
import base64
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from github import Github, Auth

BOT_TOKEN = os.getenv("BOT_TOKEN")
GH_TOKEN = os.getenv("GH_TOKEN")
REPO_NAME = os.getenv("GITHUB_REPOSITORY")
ADMIN_IDS = [8879149813]
CREATOR = "@Arhederia"
DB_PATH = "bot.db"
DB_FILE_IN_REPO = "bot.db"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

class States(StatesGroup):
    design_text = State()
    emoji_input = State()
    text_format = State()
    adm_broadcast = State()
    adm_give = State()
    adm_course = State()
    adm_manual = State()
    adm_ban = State()
    guess_number = State()
    star_amount = State()
    star_tx = State()
    adm_give_stars = State()

# ===== БАЗА =====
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
                logging.warning("Файл в GitHub не является SQLite-базой, игнорирую.")
        except Exception as e:
            logging.warning(f"База не найдена: {e}")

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
        await db.execute("""
            CREATE TABLE IF NOT EXISTS star_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount INTEGER,
                tx_id TEXT,
                status TEXT DEFAULT 'pending',
                created_at TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                price INTEGER,
                rewards TEXT
            )
        """)
        await db.commit()

    # Базовые мануалы
    manuals = await get_manuals()
    if not manuals:
        default_manuals = [
            ("Как пользоваться ботом", "1. /start — меню\n2. Выбирай раздел\n3. Следуй подсказкам"),
            ("Премиум-эмодзи", "1. /addemoji — перешли эмодзи\n2. /format — оформи текст"),
            ("Казино", "1. /bet 100 — рулетка\n2. /slots 100 — слоты\n3. /dice 100 — кубик\n4. /mines 100 — мины"),
            ("Кейсы", "1. Открой раздел «Кейсы»\n2. Выбери кейс\n3. Получи приз: монеты, звёзды, NFT"),
            ("Пополнение звёзд", "1. Нажми «Пополнить звёздами»\n2. Отправь звёзды @Arhederia\n3. Укажи сумму и ID\n4. Админ подтвердит"),
        ]
        for t, c in default_manuals:
            await add_manual(t, c)

    # Базовые кейсы
    cases = await get_cases()
    if not cases:
        await add_case("Обычный кейс", 100, "coins:50:40,coins:100:30,coins:200:15,stars:1:10,nft:1:5")
        await add_case("Редкий кейс", 300, "coins:200:35,coins:500:30,stars:2:20,nft:1:10,nft:2:5")
        await add_case("Легендарный кейс", 1000, "coins:1000:30,stars:5:25,nft:1:25,nft:3:15,nft:5:5")

    await sync_db()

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
        await db.execute("INSERT INTO courses (title, description, content) VALUES (?, ?, ?)",
                         (title, description, content))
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
        await db.execute("INSERT INTO user_emojis (user_id, emoji, emoji_id) VALUES (?, ?, ?)",
                         (user_id, emoji, emoji_id))
        await db.commit()
    await sync_db()

async def get_user_emojis(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT emoji, emoji_id FROM user_emojis WHERE user_id=?", (user_id,))
        return await cur.fetchall()

async def add_star_request(user_id, amount, tx_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO star_requests (user_id, amount, tx_id, created_at) VALUES (?, ?, ?, ?)",
            (user_id, amount, tx_id, datetime.datetime.now().isoformat())
        )
        await db.commit()
    await sync_db()

async def get_star_request(user_id, tx_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, status FROM star_requests WHERE user_id=? AND tx_id=?",
            (user_id, tx_id)
        )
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

# ===== КЛАВИАТУРЫ =====
def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎨 Дизайн", callback_data="menu_design"),
         InlineKeyboardButton(text="📚 Курсы", callback_data="menu_courses")],
        [InlineKeyboardButton(text="🧩 Премиум-эмодзи", callback_data="menu_emoji"),
         InlineKeyboardButton(text="🎮 Игры", callback_data="menu_games")],
        [InlineKeyboardButton(text="🎰 Казино", callback_data="menu_casino"),
         InlineKeyboardButton(text="⭐ Звёзды", callback_data="menu_stars")],
        [InlineKeyboardButton(text="🎁 Кейсы", callback_data="menu_cases"),
         InlineKeyboardButton(text="📖 Мануалы", callback_data="menu_manuals")],
        [InlineKeyboardButton(text="👑 Создатель", url="https://t.me/Arhederia")]
    ])

def back_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]
    ])

def admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="adm_stats")],
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="adm_broadcast")],
        [InlineKeyboardButton(text="💸 Выдать валюту", callback_data="adm_give")],
        [InlineKeyboardButton(text="⭐ Выдать звёзды", callback_data="adm_give_stars")],
        [InlineKeyboardButton(text="📚 Добавить курс", callback_data="adm_add_course")],
        [InlineKeyboardButton(text="📖 Добавить мануал", callback_data="adm_add_manual")],
        [InlineKeyboardButton(text="🚫 Бан/Разбан", callback_data="adm_ban")],
        [InlineKeyboardButton(text="⭐ Проверить пополнения", callback_data="adm_stars")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")],
    ])

# ===== СТАРТ =====
@dp.message(Command("start"))
async def start_cmd(message: Message):
    user = await get_user(message.from_user.id)
    if user[4] == 1:
        await message.answer("🚫 Ты забанен.")
        return
    await message.answer(
        f"👋 <b>Привет, {message.from_user.first_name}!</b>\n\n"
        f"💰 Баланс: <b>{user[2]}</b> монет\n"
        f"⭐ Звёзды: <b>{user[3]}</b>\n\n"
        f"👑 Создатель: {CREATOR}",
        reply_markup=main_menu()
    )

@dp.callback_query(F.data == "main_menu")
async def main_menu_cb(callback: CallbackQuery):
    await callback.message.edit_text("🏠 <b>Главное меню</b>", reply_markup=main_menu())
    await callback.answer()

@dp.message(Command("admin"))
async def admin_cmd(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Нет доступа.")
        return
    await message.answer("🛠 <b>Админ-панель</b>", reply_markup=admin_menu())

# ===== ДИЗАЙН =====
@dp.callback_query(F.data == "menu_design")
async def design_menu(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🎨 <b>Дизайн-мастерская</b>\n\nПришли текст — я оформлю его красиво.", reply_markup=back_menu())
    await state.set_state(States.design_text)
    await callback.answer()

@dp.message(States.design_text)
async def design_text(message: Message, state: FSMContext):
    await state.clear()
    t = message.text or ""
    styled = f"✨ <b>{t}</b> ✨\n\n┌────────────┐\n👑 {CREATOR}\n└────────────┘"
    await message.answer(styled, reply_markup=back_menu())

# ===== КУРСЫ =====
@dp.callback_query(F.data == "menu_courses")
async def courses_menu(callback: CallbackQuery):
    courses = await get_courses()
    if not courses:
        await callback.message.edit_text("📚 Курсов пока нет.", reply_markup=back_menu())
        await callback.answer()
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"📘 {c[1]}", callback_data=f"course_{c[0]}")] for c in courses
    ] + [[InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]])
    await callback.message.edit_text("📚 <b>Доступные курсы:</b>", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data.startswith("course_"))
async def course_view(callback: CallbackQuery):
    cid = int(callback.data.split("_")[1])
    course = await get_course(cid)
    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return
    await callback.message.edit_text(f"📘 <b>{course[0]}</b>\n\n{course[1]}", reply_markup=back_menu())
    await callback.answer()

# ===== ИГРЫ =====
@dp.callback_query(F.data == "menu_games")
async def games_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🎮 <b>Игры</b>\n\n🎲 /dice 100 — кубик\n🔢 /guess — угадай число\n",
        reply_markup=back_menu()
    )
    await callback.answer()

@dp.message(F.text.startswith("/dice"))
async def dice_cmd(message: Message):
    parts = message.text.split()
    bet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    if bet > 0:
        user = await get_user(message.from_user.id)
        if user[2] < bet:
            await message.answer("❌ Недостаточно монет.")
            return
        await update_balance(message.from_user.id, -bet)
    dice_msg = await message.answer_dice(emoji="🎲")
    await asyncio.sleep(4)
    value = dice_msg.dice.value
    if bet > 0:
        if value >= 4:
            await update_balance(message.from_user.id, bet * 2)
            await message.answer(f"🎉 Кубик: <b>{value}</b>\nПобеда! +{bet * 2} монет.")
        else:
            await message.answer(f"💀 Кубик: <b>{value}</b>\nПроигрыш. -{bet} монет.")
    else:
        await message.answer(f"🎲 Выпало: <b>{value}</b>")

@dp.message(Command("guess"))
async def guess_cmd(message: Message, state: FSMContext):
    await state.update_data(target=random.randint(1, 10))
    await state.set_state(States.guess_number)
    await message.answer("🔢 Я загадал число от 1 до 10. Напиши свою догадку:")

@dp.message(States.guess_number)
async def guess_attempt(message: Message, state: FSMContext):
    data = await state.get_data()
    target = data.get("target")
    try:
        guess = int(message.text)
    except:
        await message.answer("Введи число!")
        return
    if guess == target:
        await update_balance(message.from_user.id, 50)
        await message.answer("🎉 Угадал! +50 монет.")
    else:
        await message.answer(f"❌ Мимо. Загадано было {target}.")
    await state.clear()

# ===== КАЗИНО =====
@dp.callback_query(F.data == "menu_casino")
async def casino_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🎰 <b>Казино</b>\n\n🎲 /dice 100 — кубик\n🎡 /bet 100 — рулетка\n🎰 /slots 100 — слоты\n💣 /mines 100 — мины",
        reply_markup=back_menu()
    )
    await callback.answer()

@dp.message(F.text.startswith("/bet"))
async def bet_cmd(message: Message):
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Формат: /bet 100")
        return
    amount = int(parts[1])
    user = await get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -amount)
    if random.random() < 0.48:
        await update_balance(message.from_user.id, amount * 2)
        await message.answer(f"🎡 Рулетка: победа! +{amount * 2} монет.")
    else:
        await message.answer(f"💀 Рулетка: проигрыш. -{amount} монет.")

@dp.message(F.text.startswith("/slots"))
async def slots_cmd(message: Message):
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Формат: /slots 100")
        return
    amount = int(parts[1])
    user = await get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -amount)
    if random.random() < 0.25:
        await update_balance(message.from_user.id, amount * 3)
        await message.answer("🎰 Слоты: джекпот! +3x монет.")
    else:
        await message.answer("🎰 Слоты: мимо. -ставка.")

@dp.message(F.text.startswith("/mines"))
async def mines_cmd(message: Message):
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Формат: /mines 100")
        return
    amount = int(parts[1])
    user = await get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -amount)
    if random.random() < 0.30:
        await update_balance(message.from_user.id, amount * 2)
        await message.answer("💣 Мины: ты выжил! +2x монет.")
    else:
        await message.answer("💣 Мины: взрыв. -ставка.")

# ===== ЗВЁЗДЫ =====
@dp.callback_query(F.data == "menu_stars")
async def stars_menu(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💫 Пополнить звёздами", callback_data="star_topup")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]
    ])
    await callback.message.edit_text(
        f"⭐ <b>Звёзды</b>\n\nБаланс: <b>{user[2]}</b> монет\nЗвёзды: <b>{user[3]}</b>\n\nЕжедневный бонус: /bonus",
        reply_markup=kb
    )
    await callback.answer()

@dp.message(Command("bonus"))
async def bonus_cmd(message: Message):
    await update_balance(message.from_user.id, 50)
    await message.answer("🎁 Ежедневный бонус: +50 монет.")

@dp.callback_query(F.data == "star_topup")
async def star_topup(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        f"💫 <b>Пополнение звёздами</b>\n\n"
        f"1. Отправь звёзды в подарок: {CREATOR}\n"
        f"2. Укажи сумму в звёздах\n"
        f"3. Бот проверит 12 раз\n\n"
        f"Напиши сумму звёзд:"
    )
    await state.set_state(States.star_amount)
    await callback.answer()

@dp.message(States.star_amount)
async def star_amount_cmd(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введи целое число.")
        return
    await state.update_data(star_amount=int(message.text))
    await message.answer("✅ Теперь напиши ID транзакции:")
    await state.set_state(States.star_tx)

@dp.message(States.star_tx)
async def star_tx_cmd(message: Message, state: FSMContext):
    tx_id = message.text.strip()
    data = await state.get_data()
    amount = data.get("star_amount", 0)
    await add_star_request(message.from_user.id, amount, tx_id)
    for _ in range(12):
        req = await get_star_request(message.from_user.id, tx_id)
        if req and req[1] == "approved":
            await update_balance(message.from_user.id, amount * 10)
            await update_stars(message.from_user.id, amount)
            await message.answer(f"✅ Пополнение подтверждено! +{amount * 10} монет.")
            await state.clear()
            return
        await asyncio.sleep(5)
    await message.answer("⏳ Пополнение отправлено на проверку админу.")
    await state.clear()

# ===== ПРЕМИУМ-ЭМОДЗИ =====
@dp.callback_query(F.data == "menu_emoji")
async def emoji_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🧩 <b>Премиум-эмодзи</b>\n\n1. /addemoji — добавь эмодзи\n2. /format — оформи текст\n3. /ai — умное оформление",
        reply_markup=back_menu()
    )
    await callback.answer()

@dp.message(Command("addemoji"))
async def add_emoji_cmd(message: Message, state: FSMContext):
    await state.set_state(States.emoji_input)
    await message.answer("📥 Пришли эмодзи (пересылом) или ссылку на пак.")

@dp.message(States.emoji_input)
async def save_emoji_msg(message: Message, state: FSMContext):
    saved = 0
    if message.entities:
        for ent in message.entities:
            if ent.type == "custom_emoji":
                key = message.text[ent.offset:ent.offset + ent.length]
                await save_emoji(message.from_user.id, key, ent.custom_emoji_id)
                saved += 1
    await state.clear()
    await message.answer(f"✅ Сохранено {saved} эмодзи.")

@dp.message(Command("format"))
async def format_cmd(message: Message, state: FSMContext):
    await state.set_state(States.text_format)
    await message.answer("📝 Пришли текст.")

@dp.message(States.text_format)
async def format_text(message: Message, state: FSMContext):
    await state.clear()
    emojis = await get_user_emojis(message.from_user.id)
    text = message.text or ""
    for emoji, emoji_id in emojis:
        text = text.replace(emoji, f'<tg-emoji emoji-id="{emoji_id}">{emoji}</tg-emoji>')
    if not emojis:
        text = text.replace("🔥", '<tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>')
    await message.answer(f"✨ Готово:\n\n{text}")

@dp.message(Command("ai"))
async def ai_cmd(message: Message, state: FSMContext):
    await state.set_state(States.design_text)
    await message.answer("🤖 Пришли текст — я оформлю его.")

# ===== МАНУАЛЫ =====
@dp.callback_query(F.data == "menu_manuals")
async def manuals_menu(callback: CallbackQuery):
    manuals = await get_manuals()
    if not manuals:
        await callback.message.edit_text("📖 Мануалов пока нет.", reply_markup=back_menu())
        await callback.answer()
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"📖 {m[1]}", callback_data=f"manual_{m[0]}")] for m in manuals
    ] + [[InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]])
    await callback.message.edit_text("📖 <b>Мануалы:</b>", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data.startswith("manual_"))
async def manual_view(callback: CallbackQuery):
    mid = int(callback.data.split("_")[1])
    manual = await get_manual(mid)
    if not manual:
        await callback.answer("Мануал не найден.", show_alert=True)
        return
    await callback.message.edit_text(f"📖 <b>{manual[0]}</b>\n\n{manual[1]}", reply_markup=back_menu())
    await callback.answer()

# ===== КЕЙСЫ =====
@dp.callback_query(F.data == "menu_cases")
async def cases_menu(callback: CallbackQuery):
    cases = await get_cases()
    if not cases:
        await callback.message.edit_text("🎁 Кейсов нет.", reply_markup=back_menu())
        await callback.answer()
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎁 {c[1]} ({c[2]} монет)", callback_data=f"case_open_{c[0]}")] for c in cases
    ] + [[InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]])
    await callback.message.edit_text("🎁 <b>Выбери кейс:</b>", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data.startswith("case_open_"))
async def case_open(callback: CallbackQuery):
    cid = int(callback.data.split("_")[2])
    cases = await get_cases()
    case = next((c for c in cases if c[0] == cid), None)
    if not case:
        await callback.answer("Кейс не найден.", show_alert=True)
        return
    price = case[2]
    user = await get_user(callback.from_user.id)
    if user[2] < price:
        await callback.answer("❌ Недостаточно монет.", show_alert=True)
        return
    await update_balance(callback.from_user.id, -price)

    # Парсим призы: type:value:chance,...
    rewards = case[3].split(",")
    parsed = []
    total_chance = 0
    for r in rewards:
        parts = r.split(":")
        if len(parts) == 3:
            rtype, rvalue, rchance = parts[0], int(parts[1]), int(parts[2])
            parsed.append((rtype, rvalue, rchance))
            total_chance += rchance

    roll = random.randint(1, max(total_chance, 1))
    current = 0
    prize = parsed[-1]
    for p in parsed:
        current += p[2]
        if roll <= current:
            prize = p
            break

    rtype, rvalue, _ = prize
    if rtype == "coins":
        await update_balance(callback.from_user.id, rvalue)
        result = f"💰 +{rvalue} монет"
    elif rtype == "stars":
        await update_stars(callback.from_user.id, rvalue)
        result = f"⭐ +{rvalue} звёзд"
    elif rtype == "nft":
        await update_balance(callback.from_user.id, rvalue * 1000)
        result = f"🖼 NFT #{rvalue} (начислено {rvalue * 1000} монет)"
    else:
        result = "🎁 Приз"

    await callback.message.answer(
        f"🎉 <b>Ты открыл {case[1]}!</b>\n\n"
        f"🏆 Приз: {result}\n\n"
        f"👑 {CREATOR}"
    )
    await callback.answer()

# ===== АДМИНКА =====
@dp.callback_query(F.data == "adm_stats")
async def adm_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    users = await get_all_users()
    await callback.message.edit_text(f"📊 Всего пользователей: {len(users)}", reply_markup=admin_menu())
    await callback.answer()

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("📢 Пришли текст для рассылки:")
    await state.set_state(States.adm_broadcast)
    await callback.answer()

@dp.message(States.adm_broadcast)
async def do_broadcast(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    users = await get_all_users()
    for uid in users:
        try:
            await message.bot.send_message(uid, message.text)
        except:
            pass
    await state.clear()
    await message.answer("✅ Рассылка отправлена.")

@dp.callback_query(F.data == "adm_give")
async def adm_give(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("💸 Формат: ID сумма")
    await state.set_state(States.adm_give)
    await callback.answer()

@dp.message(States.adm_give)
async def do_give(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[0].isdigit() and parts[1].lstrip('-').isdigit():
        await update_balance(int(parts[0]), int(parts[1]))
        await message.answer("✅ Выдано.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_give_stars")
async def adm_give_stars(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("⭐ Формат: ID количество")
    await state.set_state(States.adm_give_stars)
    await callback.answer()

@dp.message(States.adm_give_stars)
async def do_give_stars(message: Message, state: FSMContext):
    if
