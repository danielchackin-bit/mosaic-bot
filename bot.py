import asyncio
import io
import os
import logging
import qrcode
from PIL import Image, ImageDraw
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties

from pyrogram import Client

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", 0))
API_HASH = os.getenv("API_HASH", "")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

user_app = None

class Cut(StatesGroup):
    waiting_grid = State()
    waiting_phone_pyro = State()
    waiting_code_pyro = State()

def get_main_keyboard():
    kb = [
        [InlineKeyboardButton(text="Сетка 2x3", callback_data="grid_2x3"),
         InlineKeyboardButton(text="Сетка 3x3", callback_data="grid_3x3")],
        [InlineKeyboardButton(text="Сетка 4x4", callback_data="grid_4x4")],
        [InlineKeyboardButton(text="Войти в аккаунт (Pyrogram)", callback_data="setup_userbot")]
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

async def animate_progress(message: Message, total: int, prefix: str, done_callback):
    steps = 10
    for i in range(steps + 1):
        filled = "▓" * i
        empty = "░" * (steps - i)
        bar = f"{prefix} [{filled}{empty}] {i * 10}%"
        try:
            await message.edit_text(bar)
        except Exception:
            pass
        await asyncio.sleep(0.1)
    await done_callback()

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я режу картинки для мозаики.\n\n"
        "1. Пришли мне фото\n"
        "2. Нажми кнопку с нужной сеткой\n"
        "3. Для автовыкладки в историю - нажми 'Войти в аккаунт'.",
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
    
    anim_msg = await callback.message.answer("Подготовка...")
    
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

    async def after_cut():
        await anim_msg.edit_text(f"Нарезано {total} кусков! Начинаю выкладку...")

    await animate_progress(anim_msg, 100, "✂️ Режу картинку", after_cut)

    global user_app
    if user_app and user_app.is_connected:
        reversed_pieces = list(reversed(pieces))
        success = True
        
        for i, (idx, piece) in enumerate(reversed_pieces):
            try:
                story_piece = make_story_format(piece)
                buf = image_to_bytes(story_piece)
                bio = io.BytesIO(buf)
                bio.name = f"story_{idx}.jpg"
                
                await user_app.send_story(chat_id="me", media=bio)
                
                # Уведомление после каждой истории
                await callback.message.answer(f"✅ История {idx}/{total} выложена!")
                
                percent = int(((i + 1) / total) * 100)
                bar = f"📤 Выкладываю в историю: [{ '▓' * int(percent/10) }{ '░' * (10 - int(percent/10)) }] {percent}% ({i+1}/{total})"
                await anim_msg.edit_text(bar)
                
                await asyncio.sleep(1.0)
                
            except Exception as e:
                error_text = str(e)
                logging.error(f"Ошибка истории: {error_text}")
                success = False
                await anim_msg.edit_text(f"❌ Ошибка Telegram: <code>{error_text}</code>")
                break
        
        if success:
            await anim_msg.edit_text(f"🎉 Готово! Все {total} историй выложены!")
        else:
            for idx, piece in pieces:
                await anim_msg.answer_photo(BufferedInputFile(image_to_bytes(piece), f"{idx}.jpg"), caption=f"{idx}/{total}")
                await asyncio.sleep(0.35)
    else:
        await anim_msg.edit_text("Юзербот не настроен. Отправляю куски в чат...")
        for idx, piece in pieces:
            await anim_msg.answer_photo(
                BufferedInputFile(image_to_bytes(piece), filename=f"part_{idx}.jpg"),
                caption=f"{idx}/{total} (ряд {(idx-1)//cols + 1}, кол {(idx-1)%cols + 1})"
            )
            await asyncio.sleep(0.35)
        
        await anim_msg.edit_text("Готово! Выкладывай куски в историю по номерам.")

@dp.callback_query(F.data == "setup_userbot")
async def setup_userbot(callback: CallbackQuery, state: FSMContext):
    global user_app, API_ID, API_HASH
    if not API_ID or not API_HASH:
        await callback.message.answer("⚠️ Ошибка: Владелец бота не указал API_ID и API_HASH.")
        return
    
    if not user_app:
        # Файл сессии будет сохраняться в папке с ботом
        user_app = Client("user_session", api_id=API_ID, api_hash=API_HASH)
    
    await callback.message.answer("Введи свой номер телефона в формате +79991234567:")
    await state.set_state(Cut.waiting_phone_pyro)

@dp.message(Cut.waiting_phone_pyro)
async def process_phone_pyro(message: Message, state: FSMContext):
    global user_app
    phone = message.text.strip()
    try:
        sent_code = await user_app.send_code(phone)
        await state.update_data(phone=phone, phone_code_hash=sent_code.phone_code_hash)
        await message.answer("✅ Код отправлен. Введи его сюда (без пробелов):")
        await state.set_state(Cut.waiting_code_pyro)
    except Exception as e:
        await message.answer(f"Ошибка: {e}\nПроверь номер.")
        await state.clear()

@dp.message(Cut.waiting_code_pyro)
async def process_code_pyro(message: Message, state: FSMContext):
    global user_app
    code = message.text.strip().replace(" ", "")
    data = await state.get_data()
    phone = data.get('phone')
    phone_code_hash = data.get('phone_code_hash')
    
    try:
        await user_app.sign_in(phone_number=phone, phone_code_hash=phone_code_hash, phone_code=code)
        await message.answer("✅ Успешно! Твой аккаунт подключен. Теперь картинки будут сами выкладываться в историю.")
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Ошибка входа: {e}")
        await state.clear()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
