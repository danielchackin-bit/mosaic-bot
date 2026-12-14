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
    adm_give_stars = State()
    adm_give_nft = State()
    adm_course = State()
    adm_manual = State()
    adm_ban = State()
    guess_number = State()
    star_amount = State()
    star_tx = State()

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
                logging.warning("Файл не SQLite, игнорирую.")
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
        await db.execute("""CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, nft_id INTEGER,
            name TEXT, rarity TEXT, created_at TEXT)""")
        await db.commit()

    manuals = await get_manuals()
    if not manuals:
        defaults = [
            ("Как пользоваться ботом", "1. /start — меню\n2. Выбирай раздел\n3. Следуй подсказкам"),
            ("Премиум-эмодзи", "1. /addemoji — перешли эмодзи\n2. /format — оформи текст"),
            ("Казино", "1. /bet 100 — рулетка\n2. /slots 100 — слоты\n3. /dice 100 — кубик\n4. /mines 100 — мины\n5. /crash 100 — краш\n6. /wheel 100 — колесо\n7. /bj 100 — блэкджек"),
            ("Кейсы и NFT", "1. Открой раздел Кейсы\n2. Выбери кейс\n3. Получи NFT в инвентарь"),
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
            try:
                await db.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
                await db.commit()
            except Exception:
                pass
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

async def get_top_users(limit=10):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id, balance FROM users ORDER BY balance DESC LIMIT ?", (limit,))
        return await cur.fetchall()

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

async def add_nft_to_inventory(user_id, nft_id, name, rarity):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO inventory (user_id, nft_id, name, rarity, created_at) VALUES (?, ?, ?, ?, ?)",
                         (user_id, nft_id, name, rarity, datetime.datetime.now().isoformat()))
        await db.commit()
    await sync_db()

async def get_user_inventory(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, nft_id, name, rarity, created_at FROM inventory WHERE user_id=? ORDER BY id DESC", (user_id,))
        return await cur.fetchall()

# ===== КЛАВИАТУРЫ (крупные кнопки в столбик) =====
def main_menu():
    kb = [
        [InlineKeyboardButton(text="🎨 Дизайн-мастерская", callback_data="menu_design")],
        [InlineKeyboardButton(text="📚 Курсы и обучение", callback_data="menu_courses")],
        [InlineKeyboardButton(text="🧩 Премиум-эмодзи", callback_data="menu_emoji")],
        [InlineKeyboardButton(text="🎮 Игры", callback_data="menu_games")],
        [InlineKeyboardButton(text="🎰 Казино", callback_data="menu_casino")],
        [InlineKeyboardButton(text="🎁 Кейсы и NFT", callback_data="menu_cases")],
        [InlineKeyboardButton(text="🎒 Инвентарь", callback_data="menu_inventory")],
        [InlineKeyboardButton(text="⭐ Звёзды и пополнение", callback_data="menu_stars")],
        [InlineKeyboardButton(text="🏆 Топ игроков", callback_data="menu_top")],
        [InlineKeyboardButton(text="📖 Мануалы", callback_data="menu_manuals")],
        [InlineKeyboardButton(text="👑 Создатель @Arhederia", url="https://t.me/Arhederia")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def back_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")]
    ])

def admin_menu():
    kb = [
        [InlineKeyboardButton(text="📊 Статистика", callback_data="adm_stats")],
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="adm_broadcast")],
        [InlineKeyboardButton(text="💸 Выдать монеты", callback_data="adm_give")],
        [InlineKeyboardButton(text="⭐ Выдать звёзды", callback_data="adm_give_stars")],
        [InlineKeyboardButton(text="🖼 Выдать NFT", callback_data="adm_give_nft")],
        [InlineKeyboardButton(text="📚 Добавить курс", callback_data="adm_add_course")],
        [InlineKeyboardButton(text="📖 Добавить мануал", callback_data="adm_add_manual")],
        [InlineKeyboardButton(text="🚫 Бан / Разбан", callback_data="adm_ban")],
        [InlineKeyboardButton(text="⭐ Заявки на пополнение", callback_data="adm_stars")],
        [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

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
        f"Выбирай раздел ниже 👇",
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
    ] + [[InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")]])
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
        "🎮 <b>Игры</b>\n\n"
        "🎲 /dice 100 — кубик\n"
        "🔢 /guess — угадай число\n"
        "🎡 /wheel 100 — колесо фортуны\n"
        "🃏 /bj 100 — блэкджек\n",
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

@dp.message(F.text.startswith("/wheel"))
async def wheel_cmd(message: Message):
    parts = message.text.split()
    bet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 100
    user = await get_user(message.from_user.id)
    if user[2] < bet:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -bet)
    sectors = ["x0", "x1.5", "x2", "x3", "x5", "x10"]
    result = random.choices(sectors, weights=[35, 25, 20, 12, 6, 2])[0]
    mult = float(result.replace("x", ""))
    if mult > 0:
        win = int(bet * mult)
        await update_balance(message.from_user.id, win)
        await message.answer(f"🎡 Колесо: <b>{result}</b>\nТы выиграл {win} монет!")
    else:
        await message.answer("🎡 Колесо: <b>x0</b>\nУвы, проигрыш.")

@dp.message(F.text.startswith("/bj"))
async def bj_cmd(message: Message):
    parts = message.text.split()
    bet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 100
    user = await get_user(message.from_user.id)
    if user[2] < bet:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -bet)
    player = random.randint(10, 21)
    dealer = random.randint(10, 21)
    if player > dealer:
        await update_balance(message.from_user.id, bet * 2)
        await message.answer(f"🃏 Блэкджек: ты {player}, дилер {dealer}\n🎉 Победа! +{bet * 2}")
    elif player == dealer:
        await update_balance(message.from_user.id, bet)
        await message.answer(f"🃏 Блэкджек: ничья ({player}). Ставка возвращена.")
    else:
        await message.answer(f"🃏 Блэкджек: ты {player}, дилер {dealer}\n💀 Проигрыш.")

# ===== КАЗИНО =====
@dp.callback_query(F.data == "menu_casino")
async def casino_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🎰 <b>Казино</b>\n\n"
        "🎲 /dice 100 — кубик\n"
        "🎡 /bet 100 — рулетка\n"
        "🎰 /slots 100 — слоты\n"
        "💣 /mines 100 — мины\n"
        "🚀 /crash 100 — краш\n"
        "🎡 /wheel 100 — колесо\n"
        "🃏 /bj 100 — блэкджек",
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

@dp.message(F.text.startswith("/crash"))
async def crash_cmd(message: Message):
    parts = message.text.split()
    bet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 100
    user = await get_user(message.from_user.id)
    if user[2] < bet:
        await message.answer("❌ Недостаточно монет.")
        return
    await update_balance(message.from_user.id, -bet)
    msg = await message.answer("🚀 Краш начинается... 1.00x")
    mult = 1.0
    crash_at = random.uniform(1.01, 5.0)
    while mult < crash_at:
        await asyncio.sleep(0.5)
        mult += 0.25
        try:
            await msg.edit_text(f"🚀 Краш: <b>{mult:.2f}x</b>")
        except Exception:
            pass
    await msg.edit_text(f"💥 Краш на <b>{mult:.2f}x</b>")
    await message.answer(f"💀 Ты не успел выйти. Проигрыш {bet} монет.")

# ===== ЗВЁЗДЫ =====
@dp.callback_query(F.data == "menu_stars")
async def stars_menu(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💫 Пополнить звёздами", callback_data="star_topup")],
        [InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data="daily_bonus")],
        [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")]
    ])
    await callback.message.edit_text(
        f"⭐ <b>Звёзды</b>\n\nБаланс: <b>{user[2]}</b> монет\nЗвёзды: <b>{user[3]}</b>",
        reply_markup=kb
    )
    await callback.answer()

@dp.callback_query(F.data == "daily_bonus")
async def daily_bonus_cb(callback: CallbackQuery):
    await update_balance(callback.from_user.id, 50)
    await callback.answer("🎁 Ежедневный бонус: +50 монет!", show_alert=True)

@dp.callback_query(F.data == "star_topup")
async def star_topup(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        f"💫 <b>Пополнение звёздами</b>\n\n1. Отправь звёзды: {CREATOR}\n2. Укажи сумму\n3. Напиши ID транзакции\n\nНапиши сумму звёзд:"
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
    await message.answer("⏳ Заявка отправлена админу. Ожидай подтверждения.")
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
    ] + [[InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")]])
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
    ] + [[InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="main_menu")]])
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

    rewards = case[3].split(",")
    parsed = []
    total_chance = 0
    for r in rewards:
        parts = r.split(":")
        if len(parts) == 3:
            parsed.append((parts[0], int(parts[1]), int(parts[2])))
            total_chance += int(parts[2])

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
        rarities = ["Common", "Rare", "Epic", "Legendary"]
        rarity = random.choice(rarities)
        nft_id = random.randint(1000, 9999)
        await add_nft_to_inventory(callback.from_user.id, nft_id, "NFT-Карточка", rarity)
        result = f"🖼 NFT #{nft_id} ({rarity}) — добавлено в инвентарь!"
    else:
        result = "🎁 Приз"

    await callback.message.answer(
        f"🎉 <b>Ты открыл {case[1]}!</b>\n\n🏆 Приз: {result}\n\n👑 {CREATOR}"
    )
    await callback.answer()

# ===== ИНВЕНТАРЬ =====
@dp.callback_query(F.data == "menu_inventory")
async def inventory_menu(callback: CallbackQuery):
    items = await get_user_inventory(callback.from_user.id)
    if not items:
        await callback.message.edit_text("🎒 <b>Инвентарь пуст</b>\n\nОткрывай кейсы, чтобы получить NFT!", reply_markup=back_menu())
        await callback.answer()
        return
    lines = []
    for item in items[:20]:
        _, nft_id, name, rarity, created = item
        emoji = {"Common": "⚪", "Rare": "🔵", "Epic": "🟣", "Legendary": "🟡"}.get(rarity, "⚪")
        lines.append(f"{emoji} <b>{name}</b> #{nft_id} ({rarity})")
    text = "🎒 <b>Твой инвентарь:</b>\n\n" + "\n".join(lines)
    await callback.message.edit_text(text, reply_markup=back_menu())
    await callback.answer()

# ===== ТОП =====
@dp.callback_query(F.data == "menu_top")
async def top_menu(callback: CallbackQuery):
    top = await get_top_users(10)
    if not top:
        await callback.message.edit_text("🏆 Топ пока пуст.", reply_markup=back_menu())
        await callback.answer()
        return
    lines = []
    for i, (uid, bal) in enumerate(top, 1):
        lines.append(f"{i}. <code>{uid}</code> — <b>{bal}</b> 💰")
    await callback.message.edit_text("🏆 <b>Топ игроков:</b>\n\n" + "\n".join(lines), reply_markup=back_menu())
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
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[0].isdigit() and parts[1].lstrip('-').isdigit():
        await update_stars(int(parts[0]), int(parts[1]))
        await message.answer("✅ Звёзды выданы.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_give_nft")
async def adm_give_nft(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("🖼 Формат: ID редкость (Common/Rare/Epic/Legendary)")
    await state.set_state(States.adm_give_nft)
    await callback.answer()

@dp.message(States.adm_give_nft)
async def do_give_nft(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[0].isdigit():
        user_id = int(parts[0])
        rarity = parts[1].capitalize()
        nft_id = random.randint(1000, 9999)
        await add_nft_to_inventory(user_id, nft_id, "NFT-Карточка", rarity)
        await message.answer(f"✅ NFT #{nft_id} ({rarity}) выдан пользователю {user_id}.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_add_course")
async def adm_add_course(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("📚 Формат: Название | Описание | Контент")
    await state.set_state(States.adm_course)
    await callback.answer()

@dp.message(States.adm_course)
async def do_add_course(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split("|")
    if len(parts) == 3:
        await add_course(parts[0].strip(), parts[1].strip(), parts[2].strip())
        await message.answer("✅ Курс добавлен.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_add_manual")
async def adm_add_manual(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("📖 Формат: Название | Контент")
    await state.set_state(States.adm_manual)
    await callback.answer()

@dp.message(States.adm_manual)
async def do_add_manual(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split("|")
    if len(parts) == 2:
        await add_manual(parts[0].strip(), parts[1].strip())
        await message.answer("✅ Мануал добавлен.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_ban")
async def adm_ban(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await callback.message.answer("🚫 Формат: ID 1(бан)/0(разбан)")
    await state.set_state(States.adm_ban)
    await callback.answer()

@dp.message(States.adm_ban)
async def do_ban(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[0].isdigit() and parts[1] in ("0", "1"):
        await ban_user(int(parts[0]), int(parts[1]))
        await message.answer("✅ Готово.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_stars")
async def adm_stars(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    pending = await get_pending_star_requests()
    if not pending:
        await callback.message.answer("Нет заявок.")
        await callback.answer()
        return
    for r in pending:
        req_id, user_id, amount, tx_id = r
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"star_ok_{req_id}"),
             InlineKeyboardButton(text="❌ Отклонить", callback_data=f"star_no_{req_id}")]
        ])
        await callback.message.answer(
            f"⭐ Заявка #{req_id}\n👤 User: <code>{user_id}</code>\n💫 Сумма: <b>{amount}</b>\n🧾 TX: <code>{tx_id}</code>",
            reply_markup=kb
        )
    await callback.answer()

@dp.callback_query(F.data.startswith("star_ok_"))
async def star_approve(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    req_id = int(callback.data.split("_")[2])
    await set_star_request_status(req_id, "approved")
    async with aiosqlite.connect(DB_PATH) as conn:
        cur = await conn.execute("SELECT user_id, amount FROM star_requests WHERE id=?", (req_id,))
        row = await cur.fetchone()
    if row:
        user_id, amount = row
        await update_balance(user_id, amount * 10)
        await update_stars(user_id, amount)
        try:
            await bot.send_message(user_id, f"✅ Пополнение на {amount}⭐ подтверждено! +{amount * 10} монет.")
        except:
            pass
    await callback.message.edit_text(f"✅ Заявка #{req_id} подтверждена.")
    await callback.answer()

@dp.callback_query(F.data.startswith("star_no_"))
async def star_reject(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    req_id = int(callback.data.split("_")[2])
    await set_star_request_status(req_id, "rejected")
    await callback.message.edit_text(f"❌ Заявка #{req_id} отклонена.")
    await callback.answer()

async def main():
    await init_db()
    logging.info("🚀 Бот запущен!")
    while True:
        try:
            await dp.start_polling(bot)
        except Exception as e:
            logging.error(f"Polling упал: {e}. Перезапуск через 10 секунд...")
            await asyncio.sleep(10)

if __name__ == "__main__":
    asyncio.run(main())
