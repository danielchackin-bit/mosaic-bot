import asyncio
import os
import logging
import random
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties

import db_part as db

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [8879149813]
CREATOR = "@Arhederia"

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
    adm_course = State()
    adm_manual = State()
    adm_ban = State()
    guess_number = State()
    star_amount = State()
    star_tx = State()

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
        [InlineKeyboardButton(text="👑 Создатель", url="https://t.me/Arhederia")],
    ])

def back_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]
    ])

def admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="adm_stats")],
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="adm_broadcast")],
        [InlineKeyboardButton(text="💸 Выдать монеты", callback_data="adm_give")],
        [InlineKeyboardButton(text="⭐ Выдать звёзды", callback_data="adm_give_stars")],
        [InlineKeyboardButton(text="📚 Добавить курс", callback_data="adm_add_course")],
        [InlineKeyboardButton(text="📖 Добавить мануал", callback_data="adm_add_manual")],
        [InlineKeyboardButton(text="🚫 Бан/Разбан", callback_data="adm_ban")],
        [InlineKeyboardButton(text="⭐ Заявки на пополнение", callback_data="adm_stars")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")],
    ])

@dp.message(Command("start"))
async def start_cmd(message: Message):
    user = await db.get_user(message.from_user.id)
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

@dp.callback_query(F.data == "menu_design")
async def design_menu(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🎨 <b>Дизайн-мастерская</b>\n\nПришли текст — я оформлю его.", reply_markup=back_menu())
    await state.set_state(States.design_text)
    await callback.answer()

@dp.message(States.design_text)
async def design_text(message: Message, state: FSMContext):
    await state.clear()
    t = message.text or ""
    styled = f"✨ <b>{t}</b> ✨\n\n┌────────────┐\n👑 {CREATOR}\n└────────────┘"
    await message.answer(styled, reply_markup=back_menu())

@dp.callback_query(F.data == "menu_courses")
async def courses_menu(callback: CallbackQuery):
    courses = await db.get_courses()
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
    course = await db.get_course(cid)
    if not course:
        await callback.answer("Курс не найден.", show_alert=True)
        return
    await callback.message.edit_text(f"📘 <b>{course[0]}</b>\n\n{course[1]}", reply_markup=back_menu())
    await callback.answer()

@dp.callback_query(F.data == "menu_games")
async def games_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        "🎮 <b>Игры</b>\n\n🎲 /dice 100 — кубик\n🔢 /guess — угадай число",
        reply_markup=back_menu()
    )
    await callback.answer()

@dp.message(F.text.startswith("/dice"))
async def dice_cmd(message: Message):
    parts = message.text.split()
    bet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    if bet > 0:
        user = await db.get_user(message.from_user.id)
        if user[2] < bet:
            await message.answer("❌ Недостаточно монет.")
            return
        await db.update_balance(message.from_user.id, -bet)
    dice_msg = await message.answer_dice(emoji="🎲")
    await asyncio.sleep(4)
    value = dice_msg.dice.value
    if bet > 0:
        if value >= 4:
            await db.update_balance(message.from_user.id, bet * 2)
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
        await db.update_balance(message.from_user.id, 50)
        await message.answer("🎉 Угадал! +50 монет.")
    else:
        await message.answer(f"❌ Мимо. Загадано было {target}.")
    await state.clear()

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
    user = await db.get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await db.update_balance(message.from_user.id, -amount)
    if random.random() < 0.48:
        await db.update_balance(message.from_user.id, amount * 2)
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
    user = await db.get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await db.update_balance(message.from_user.id, -amount)
    if random.random() < 0.25:
        await db.update_balance(message.from_user.id, amount * 3)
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
    user = await db.get_user(message.from_user.id)
    if user[2] < amount:
        await message.answer("❌ Недостаточно монет.")
        return
    await db.update_balance(message.from_user.id, -amount)
    if random.random() < 0.30:
        await db.update_balance(message.from_user.id, amount * 2)
        await message.answer("💣 Мины: ты выжил! +2x монет.")
    else:
        await message.answer("💣 Мины: взрыв. -ставка.")

@dp.callback_query(F.data == "menu_stars")
async def stars_menu(callback: CallbackQuery):
    user = await db.get_user(callback.from_user.id)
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
    await db.update_balance(message.from_user.id, 50)
    await message.answer("🎁 Ежедневный бонус: +50 монет.")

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
    await db.add_star_request(message.from_user.id, amount, tx_id)
    await message.answer("⏳ Заявка отправлена админу. Ожидай подтверждения.")
    await state.clear()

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
                await db.save_emoji(message.from_user.id, key, ent.custom_emoji_id)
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
    emojis = await db.get_user_emojis(message.from_user.id)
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

@dp.callback_query(F.data == "menu_manuals")
async def manuals_menu(callback: CallbackQuery):
    manuals = await db.get_manuals()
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
    manual = await db.get_manual(mid)
    if not manual:
        await callback.answer("Мануал не найден.", show_alert=True)
        return
    await callback.message.edit_text(f"📖 <b>{manual[0]}</b>\n\n{manual[1]}", reply_markup=back_menu())
    await callback.answer()

@dp.callback_query(F.data == "menu_cases")
async def cases_menu(callback: CallbackQuery):
    cases = await db.get_cases()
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
    cases = await db.get_cases()
    case = next((c for c in cases if c[0] == cid), None)
    if not case:
        await callback.answer("Кейс не найден.", show_alert=True)
        return
    price = case[2]
    user = await db.get_user(callback.from_user.id)
    if user[2] < price:
        await callback.answer("❌ Недостаточно монет.", show_alert=True)
        return
    await db.update_balance(callback.from_user.id, -price)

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
        await db.update_balance(callback.from_user.id, rvalue)
        result = f"💰 +{rvalue} монет"
    elif rtype == "stars":
        await db.update_stars(callback.from_user.id, rvalue)
        result = f"⭐ +{rvalue} звёзд"
    elif rtype == "nft":
        await db.update_balance(callback.from_user.id, rvalue * 1000)
        result = f"🖼 NFT #{rvalue} (начислено {rvalue * 1000} монет)"
    else:
        result = "🎁 Приз"

    await callback.message.answer(
        f"🎉 <b>Ты открыл {case[1]}!</b>\n\n🏆 Приз: {result}\n\n👑 {CREATOR}"
    )
    await callback.answer()

@dp.callback_query(F.data == "adm_stats")
async def adm_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    users = await db.get_all_users()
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
    users = await db.get_all_users()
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
        await db.update_balance(int(parts[0]), int(parts[1]))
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
        await db.update_stars(int(parts[0]), int(parts[1]))
        await message.answer("✅ Звёзды выданы.")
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
        await db.add_course(parts[0].strip(), parts[1].strip(), parts[2].strip())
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
        await db.add_manual(parts[0].strip(), parts[1].strip())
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
        await db.ban_user(int(parts[0]), int(parts[1]))
        await message.answer("✅ Готово.")
    else:
        await message.answer("❌ Неверный формат.")
    await state.clear()

@dp.callback_query(F.data == "adm_stars")
async def adm_stars(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    pending = await db.get_pending_star_requests()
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
    await db.set_star_request_status(req_id, "approved")
    async with __import__("aiosqlite").connect("bot.db") as conn:
        cur = await conn.execute("SELECT user_id, amount FROM star_requests WHERE id=?", (req_id,))
        row = await cur.fetchone()
    if row:
        user_id, amount = row
        await db.update_balance(user_id, amount * 10)
        await db.update_stars(user_id, amount)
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
    await db.set_star_request_status(req_id, "rejected")
    await callback.message.edit_text(f"❌ Заявка #{req_id} отклонена.")
    await callback.answer()

async def main():
    await db.init_db()
    logging.info("🚀 Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
