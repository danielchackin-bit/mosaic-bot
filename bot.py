import asyncio
import io
import os
import logging
from PIL import Image, ImageDraw
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from telethon import TelegramClient

# --- НАСТРОЙКИ ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", 0))         # Получи на my.telegram.org
API_HASH = os.getenv("API_HASH", "")         # Получи на my.telegram.org
# ----------------

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

# Клиент для работы от твоего лица (Юзербот)
user_client = TelegramClient('user_session', API_ID, API_HASH)

class Cut(StatesGroup):
    waiting_grid = State()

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

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я режу картинки для мозаики в историях.\n\n"
        "1. Пришли мне фото\n"
        "2. Выбери сетку (например, 4x4)\n"
        "3. Отправлю куски в правильном порядке\n\n"
        "Выкладывай в историю по номерам."
    )

@dp.message(F.photo)
async def on_photo(message: Message, state: FSMContext):
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    file_bytes = await bot.download_file(file.file_path)
    await state.update_data(image_bytes=file_bytes.read())
    await state.set_state(Cut.waiting_grid)
    await message.answer(
        "Сколько колонок и строк? Напиши например:\n"
        "4x4 (16 частей)\n"
        "3x4 (12 частей)"
    )

@dp.message(Cut.waiting_grid)
async def on_grid(message: Message, state: FSMContext):
    grid = parse_grid(message.text or "")
    if not grid:
        await message.answer("Не понял. Напиши например 4x4.")
        return

    cols, rows = grid
    data = await state.get_data()
    await state.clear()

    try:
        img = Image.open(io.BytesIO(data["image_bytes"]))
    except Exception:
        await message.answer("Не смог открыть картинку, пришли ещё раз.")
        return

    pieces = cut_image(img, cols, rows, border=3)
    total = len(pieces)

    await message.answer(f"Режу на {cols}×{rows} = {total} кусков.\nВыкладывай по порядку: 1 → {total}.")

    # --- АВТОВЫКЛАДЫВАНИЕ В ИСТОРИЮ (ЮЗЕРБОТ) ---
    # В историях Телеграм лента идет снизу вверх, поэтому реверсим список кусков
    reversed_pieces = list(reversed(pieces))
    
    try:
        await user_client.start()
        for idx, piece in reversed_pieces:
            buf = image_to_bytes(piece)
            # Загружаем фото в Телеграм (от лица юзербота)
            uploaded = await user_client.upload_file(buf)
            # Публикуем в историю
            await user_client.send_file(
                "me", 
                uploaded, 
                force_document=False,
                caption=f"{idx}/{total}"
            )
            await asyncio.sleep(1.5)  # Задержка, чтобы Телеграм не выдал лимит
        
        await message.answer("Готово! Все куски автоматически выложены в твою историю 🎉")
    except Exception as e:
        logging.error(f"Ошибка юзербота: {e}")
        await message.answer("Не удалось выложить в историю через твой аккаунт. Возможно, неверный API ID или сессия. Куски отправлены в чат.")
        
        # Если юзербот упал, кидаем куски просто в чат
        for idx, piece in pieces:
            buf = image_to_bytes(piece)
            await message.answer_photo(
                BufferedInputFile(buf, filename=f"part_{idx}.jpg"),
                caption=f"{idx}/{total} (ряд {(idx-1)//cols + 1}, кол {(idx-1)%cols + 1})"
            )
            await asyncio.sleep(0.35)

@dp.message()
async def fallback(message: Message):
    await message.answer("Пришли фото — и я разрежу его на куски для историй.")

async def main():
    # Авторизация юзербота
    if API_ID and API_HASH:
        await user_client.start()
    else:
        logging.warning("API_ID или API_HASH не указаны. Юзербот (автоистории) работать не будет.")
        
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
