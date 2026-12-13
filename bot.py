import asyncio
import io
import os
import logging
from PIL import Image, ImageDraw
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from telethon import TelegramClient, functions

BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬ_СЮДА_ТОКЕН")
API_ID = int(os.getenv("API_ID", 0))
API_HASH = os.getenv("API_HASH", "")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

# Клиент юзербота (создается при настройке)
user_client = None

class Cut(StatesGroup):
    waiting_grid = State()
    waiting_auth_phone = State()
    waiting_auth_code = State()
    waiting_auth_password = State()

def get_main_keyboard():
    kb = [
        [InlineKeyboardButton(text="Сетка 2x3", callback_data="grid_2x3"),
         InlineKeyboardButton(text="Сетка 3x3", callback_data="grid_3x3")],
        [InlineKeyboardButton(text="Сетка 4x4", callback_data="grid_4x4")],
        [InlineKeyboardButton(text="Настроить автовыкладку в историю", callback_data="setup_userbot")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def parse_grid(text: str):
    text = text.lower().replace("х", "x").replace(" ", "x").strip()
    parts = text.split("x")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    cols, rows = int(parts[0]), int(parts[1])
    if not (1 <= cols <= 8 and 1 <= rows <= 8):
        return None
    return cols, rows

def cut_image(image: Image.Image, cols: int, rows: int, border: int = 3):
    image = image.convert("RGB")
    w, h = image.size
    cw = w // cols
    ch = h // rows
    new_w, new_h = cw * cols, ch * rows
    if (new_w, new_h) != (w, h):
        left = (w - new_w) // 2
        top = (h - new_h) // 2
        image = image.crop((left, top, left + new_w, top + new_h))

    pieces = []
    idx = 1
    for r in range(rows):
        for c in range(cols):
            box = (c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)
            piece = image.crop(box)

            if border:
                framed = Image.new("RGB", (piece.width, piece.height), "white")
                draw = ImageDraw.Draw(framed)
                draw.rectangle([0, 0, piece.width-1, piece.height-1], outline="white", width=border)
                framed.paste(piece, (border, border))
                piece = framed

            pieces.append((idx, piece))
            idx += 1
    return pieces

def image_to_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()

# --- Обработчики ---

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я режу картинки для мозаики.\n\n"
        "1. Пришли мне фото\n"
        "2. Нажми кнопку с нужной сеткой\n"
        "3. Я либо выложу их в твою историю (если настроен юзербот), либо отправлю в чат.",
        reply_markup=get_main_keyboard()
    )

@dp.message(F.photo)
async def on_photo(message: Message, state: FSMContext):
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    file_bytes = await bot.download_file(file.file_path)
    await state.update_data(image_bytes=file_bytes.read())
    await state.set_state(Cut.waiting_grid)
    
    await message.answer(
        "Фото получено! Выбери сетку на клавиатуре ниже:",
        reply_markup=get_main_keyboard()
    )

@dp.callback_query(F.data.startswith("grid_"))
async def on_grid_button(callback: CallbackQuery, state: FSMContext):
    grid_str = callback.data.replace("grid_", "")
    cols, rows = map(int, grid_str.split("x"))
    
    data = await state.get_data()
    await state.clear()
    await callback.message.edit_text(f"Режу на {cols}×{rows}...")

    if "image_bytes" not in data:
        await callback.message.answer("Сначала пришли мне фото!")
        return

    try:
        img = Image.open(io.BytesIO(data["image_bytes"]))
    except Exception:
        await callback.message.answer("Не смог открыть картинку, пришли ещё раз.")
        return

    pieces = cut_image(img, cols, rows, border=3)
    total = len(pieces)

    # Если настроен юзербот - выкладываем
    global user_client
    if user_client and user_client.is_connected():
        await callback.message.answer("Выкладываю в твою историю через аккаунт...")
        reversed_pieces = list(reversed(pieces)) # Реверсим для историй
        try:
            for idx, piece in reversed_pieces:
                buf = image_to_bytes(piece)
                uploaded = await user_client.upload_file(buf)
                await user_client(functions.stories.SendStoryRequest(
                    peer=await user_client.get_input_entity('me'),
                    media=uploaded,
                    privacy_rules=[functions.stories.InputPrivacyRule(value='all')]
                ))
                await asyncio.sleep(1.5)
            await callback.message.answer("Готово! Куски выложены в историю 🎉")
        except Exception as e:
            logging.error(f"Ошибка юзербота: {e}")
            await callback.message.answer(f"Ошибка выкладки: {e}\nОтправляю в чат.")
            for idx, piece in pieces:
                await callback.message.answer_photo(BufferedInputFile(image_to_bytes(piece), f"{idx}.jpg"), caption=f"{idx}/{total}")
    else:
        await callback.message.answer("Юзербот не настроен. Отправляю куски в чат (выкладывай вручную по номерам).")
        for idx, piece in pieces:
            await callback.message.answer_photo(
                BufferedInputFile(image_to_bytes(piece), filename=f"part_{idx}.jpg"),
                caption=f"{idx}/{total} (ряд {(idx-1)//cols + 1}, кол {(idx-1)%cols + 1})"
            )
            await asyncio.sleep(0.35)

# --- Настройка Юзербота ---

@dp.callback_query(F.data == "setup_userbot")
async def setup_userbot(callback: CallbackQuery, state: FSMContext):
    global API_ID, API_HASH
    if not API_ID or not API_HASH:
        await callback.message.answer(
            "⚠️ Ошибка: Владелец бота не указал API_ID и API_HASH в настройках.\n"
            "Зайди на my.telegram.org, создай приложение и добавь переменные окружения API_ID и API_HASH."
        )
        return
    
    await state.set_state(Cut.waiting_auth_phone)
    await callback.message.answer("Введи свой номер телефона в формате +79991234567:")

@dp.message(Cut.waiting_auth_phone)
async def process_phone(message: Message, state: FSMContext):
    global user_client, API_ID, API_HASH
    phone = message.text.strip()
    
    # Создаем клиент, если его нет
    if not user_client:
        user_client = TelegramClient('user_session', API_ID, API_HASH)
    
    await user_client.connect()
    try:
        sent_code = await user_client.send_code_request(phone)
        await state.update_data(phone=phone, phone_code_hash=sent_code.phone_code_hash)
        await state.set_state(Cut.waiting_auth_code)
        await message.answer("Введи код из Telegram (СМС или сообщение):")
    except Exception as e:
        await message.answer(f"Ошибка: {e}\nПроверь номер.")
        await state.clear()

@dp.message(Cut.waiting_auth_code)
async def process_code(message: Message, state: FSMContext):
    global user_client
    code = message.text.strip()
    data = await state.get_data()
    phone = data['phone']
    phone_code_hash = data['phone_code_hash']

    try:
        await user_client.sign_in(phone, code, phone_code_hash=phone_code_hash)
        await message.answer("✅ Успешно! Твой аккаунт подключен. Теперь картинки будут сами выкладываться в историю.")
        await state.clear()
    except Exception as e:
        if "SessionPasswordNeeded" in str(e):
            await state.set_state(Cut.waiting_auth_password)
            await message.answer("У тебя включена двухфакторная аутентификация. Введи пароль:")
        else:
            await message.answer(f"Ошибка входа: {e}")
            await state.clear()

@dp.message(Cut.waiting_auth_password)
async def process_password(message: Message, state: FSMContext):
    global user_client
    password = message.text.strip()
    try:
        await user_client.sign_in(password=password)
        await message.answer("✅ Успешно! Твой аккаунт подключен. Теперь картинки будут сами выкладываться в историю.")
        await state.clear()
    except Exception as e:
        await message.answer(f"Ошибка: {e}")
        await state.clear()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
