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
from telethon import TelegramClient, functions

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", 0))
API_HASH = os.getenv("API_HASH", "")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

user_client = None
qr_login_token = None

class Cut(StatesGroup):
    waiting_grid = State()
    waiting_qr_scan = State()

def get_main_keyboard():
    kb = [
        [InlineKeyboardButton(text="Сетка 2x3", callback_data="grid_2x3"),
         InlineKeyboardButton(text="Сетка 3x3", callback_data="grid_3x3")],
        [InlineKeyboardButton(text="Сетка 4x4", callback_data="grid_4x4")],
        [InlineKeyboardButton(text="Войти в аккаунт (QR)", callback_data="setup_userbot")]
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

def generate_qr_code(url: str) -> bytes:
    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я режу картинки для мозаики.\n\n"
        "1. Пришли мне фото\n"
        "2. Нажми кнопку с нужной сеткой\n"
        "3. Для автовыкладки в историю - нажми 'Войти в аккаунт (QR)'.",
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

    global user_client
    if user_client and user_client.is_connected():
        await callback.message.answer("Выкладываю в твою историю через аккаунт...")
        reversed_pieces = list(reversed(pieces))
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
        await callback.message.answer("Юзербот не настроен. Отправляю куски в чат.")
        for idx, piece in pieces:
            await callback.message.answer_photo(
                BufferedInputFile(image_to_bytes(piece), filename=f"part_{idx}.jpg"),
                caption=f"{idx}/{total} (ряд {(idx-1)//cols + 1}, кол {(idx-1)%cols + 1})"
            )
            await asyncio.sleep(0.35)

# --- Настройка Юзербота через QR ---

@dp.callback_query(F.data == "setup_userbot")
async def setup_userbot(callback: CallbackQuery, state: FSMContext):
    global user_client, API_ID, API_HASH, qr_login_token
    if not API_ID or not API_HASH:
        await callback.message.answer("⚠️ Ошибка: Владелец бота не указал API_ID и API_HASH.")
        return
    
    if not user_client:
        user_client = TelegramClient('user_session', API_ID, API_HASH)
    
    await user_client.connect()
    
    try:
        qr_login = await user_client.qr_login()
        qr_login_token = qr_login
        qr_url = f"tg://login?token={qr_login.url.split('token=')[1]}"
        
        qr_bytes = generate_qr_code(qr_url)
        await callback.message.answer_photo(
            BufferedInputFile(qr_bytes, filename="qr.png"),
            caption="Отсканируй этот QR-код в Telegram:\nНастройки -> Устройства -> Подключить устройство.\n\n⚠️ Этот код действует 30 секунд!"
        )
        
        await state.set_state(Cut.waiting_qr_scan)
        
        # Ждем сканирования в фоне
        async def wait_for_scan():
            try:
                await asyncio.wait_for(qr_login.wait(), timeout=60)
                await callback.message.answer("✅ Успешно! Твой аккаунт подключен. Теперь картинки будут сами выкладываться в историю.")
            except asyncio.TimeoutError:
                await callback.message.answer("❌ Время вышло. Попробуй нажать кнопку входа снова.")
            except Exception as e:
                await callback.message.answer(f"❌ Ошибка: {e}")
        
        asyncio.create_task(wait_for_scan())
        
    except Exception as e:
        await callback.message.answer(f"Ошибка при создании QR-кода: {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
