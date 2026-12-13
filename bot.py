import asyncio
import io
import os
import logging
import aiohttp
from PIL import Image, ImageDraw
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BusinessConnection
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties

BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

# Хранилище для business_connection_id
business_connections = {}

class Cut(StatesGroup):
    waiting_grid = State()

def get_main_keyboard():
    kb = [
        [InlineKeyboardButton(text="Сетка 2x3 🧩", callback_data="grid_2x3"),
         InlineKeyboardButton(text="Сетка 3x3 🧩", callback_data="grid_3x3")],
        [InlineKeyboardButton(text="Сетка 4x4 🧩", callback_data="grid_4x4")]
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

def make_story_format(img: Image.Image) -> Image.Image:
    target_size = (1080, 1920)
    img_ratio = img.width / img.height
    target_ratio = target_size[0] / target_size[1]
    
    if img_ratio > target_ratio:
        new_w = target_size[0]
        new_h = int(new_w / img_ratio)
    else:
        new_h = target_size[1]
        new_w = int(new_h * img_ratio)
        
    img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    story_img = Image.new("RGB", target_size, "white")
    left = (target_size[0] - new_w) // 2
    top = (target_size[1] - new_h) // 2
    story_img.paste(img, (left, top))
    return story_img

def image_to_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()

async def send_story_via_api(image_bytes: bytes, business_conn_id: str, caption: str = ""):
    async with aiohttp.ClientSession() as session:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendStory"
        
        data = aiohttp.FormData()
        data.add_field('business_connection_id', business_conn_id)
        data.add_field('content', '{"type": "photo"}')
        data.add_field('caption', caption)
        data.add_field('active_period', '86400')
        data.add_field('photo', image_bytes, filename="story.jpg", content_type="image/jpeg")
        
        async with session.post(url, data=data) as response:
            res = await response.json()
            if not res.get("ok"):
                raise Exception(f"Telegram API error: {res}")
            return res

# --- ЛОВИМ ПОДКЛЮЧЕНИЕ TELEGRAM BUSINESS ---
@dp.business_connection()
async def on_business_connection(connection: BusinessConnection):
    # Сохраняем ID подключения
    business_connections[connection.user.id] = connection.id
    logging.info(f"Business connection ID: {connection.id} для пользователя {connection.user.id}")
    
    # Отправляем приветствие
    await bot.send_message(
        connection.user.id, 
        "✅ <b>Бот успешно подключен к Telegram Business!</b>\n\n"
        "Теперь я могу выкладывать истории за тебя. Просто пришли мне фото и выбери сетку! 🚀"
    )

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "🌟 <b>Привет! Я бот для мозаики в историях.</b>\n\n"
        "1. Пришли мне фото 📸\n"
        "2. Выбери сетку 🧩\n"
        "3. Я выложу куски в твою историю 🎉\n\n"
        "⚠️ <b>Важно:</b> Чтобы бот работал, убедись, что он подключен в настройках <b>Telegram Business</b>."
    )

@dp.message(F.photo)
async def on_photo(message: Message, state: FSMContext):
    if message.from_user.id not in business_connections:
        await message.answer("⚠️ Бот не видит подключение к Business. Переподключи меня в настройках Telegram Business.")
        return
        
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    file_bytes = await bot.download_file(file.file_path)
    await state.update_data(image_bytes=file_bytes.read())
    await state.set_state(Cut.waiting_grid)
    
    await message.answer(
        "✅ <b>Фото получено!</b> Выбери сетку на клавиатуре ниже:",
        reply_markup=get_main_keyboard()
    )

@dp.callback_query(F.data.startswith("grid_"))
async def on_grid_button(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in business_connections:
        await callback.answer("Сначала переподключи бота в Business.", show_alert=True)
        return
        
    grid_str = callback.data.replace("grid_", "")
    cols, rows = map(int, grid_str.split("x"))
    
    data = await state.get_data()
    await state.clear()
    
    anim_msg = await callback.message.answer("✂️ <b>Режу картинку...</b>")
    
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
    business_conn_id = business_connections[callback.from_user.id]

    # Красивая анимация загрузки
    await anim_msg.edit_text(f"🧩 <b>Нарезано {total} кусков!</b>\nНачинаю выкладывать в историю... 🚀")
    await asyncio.sleep(1)

    success = True
    for i, (idx, piece) in enumerate(reversed(pieces)):
        try:
            story_piece = make_story_format(piece)
            buf = image_to_bytes(story_piece)

            await send_story_via_api(buf, business_conn_id, caption=f"{idx}/{total}")
            
            await callback.message.answer(f"✅ История {idx}/{total} выложена! 🎉")
            await asyncio.sleep(1.5)
            
        except Exception as e:
            error_text = str(e)
            logging.error(f"Ошибка истории: {error_text}")
            success = False
            await anim_msg.edit_text(f"❌ <b>Ошибка:</b> <code>{error_text}</code>")
            break
    
    if success:
        await anim_msg.edit_text(
            f"🎉 <b>Готово!</b> Все {total} историй выложены!\n"
            f"✨ Зайди в свой профиль и посмотри на мозаику!"
        )
    else:
        for idx, piece in pieces:
            await anim_msg.answer_photo(BufferedInputFile(image_to_bytes(piece), f"{idx}.jpg"), caption=f"{idx}/{total}")
            await asyncio.sleep(0.35)

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
