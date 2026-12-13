import asyncio
import io
import os
import logging
from PIL import Image, ImageDraw
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties

BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

class Cut(StatesGroup):
    waiting_grid = State()

def get_main_keyboard():
    kb = [
        [InlineKeyboardButton(text="Сетка 2x3", callback_data="grid_2x3"),
         InlineKeyboardButton(text="Сетка 3x3", callback_data="grid_3x3")],
        [InlineKeyboardButton(text="Сетка 4x4", callback_data="grid_4x4")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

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
        "Привет! Я режу картинки для мозаики.\n\n"
        "1. Пришли мне фото\n"
        "2. Нажми кнопку с нужной сеткой\n"
        "3. Получишь альбом с кусками. Нажми 'Поделиться' -> 'В историю'.",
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
    
    anim_msg = await callback.message.answer("✂️ Режу картинку...")
    
    if "image_bytes" not in data:
        await anim_msg.edit_text("Сначала пришли мне фото!")
        return

    try:
        img = Image.open(io.BytesIO(data["image_bytes"]))
    except Exception:
        await anim_msg.edit_text("Не смог открыть картинку, пришли ещё раз.")
        return

    pieces = cut_image(img, cols, rows, border=3)
    total = len(pieces)

    await anim_msg.edit_text(f"Нарезано {total} кусков! Отправляю альбомом...")

    media_group = []
    for idx, piece in pieces:
        buf = image_to_bytes(piece)
        media_group.append(
            InputMediaPhoto(
                media=BufferedInputFile(buf, filename=f"part_{idx}.jpg"),
                caption=f"{idx}/{total} (ряд {(idx-1)//cols + 1}, кол {(idx-1)%cols + 1})"
            )
        )

    # Отправляем альбомом по 10 штук (лимит Телеграма)
    for i in range(0, len(media_group), 10):
        chunk = media_group[i:i+10]
        await callback.message.answer_media_group(media=chunk)
        await asyncio.sleep(0.5)

    await anim_msg.edit_text("🎉 Готово! Нажми на каждый кусок -> 'Поделиться' -> 'В историю'.")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
