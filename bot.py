import asyncio
import io
import os
import logging
import aiohttp
from PIL import Image, ImageDraw

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

logging.basicConfig(level=logging.INFO)

# Хранилище для business_connection_id
business_connections = {}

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

async def send_message(chat_id, text):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/sendMessage"
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        async with session.post(url, json=payload) as response:
            return await response.json()

async def send_photo(chat_id, image_bytes, caption=""):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/sendPhoto"
        data = aiohttp.FormData()
        data.add_field('chat_id', str(chat_id))
        data.add_field('caption', caption)
        data.add_field('photo', image_bytes, filename="part.jpg", content_type="image/jpeg")
        async with session.post(url, data=data) as response:
            return await response.json()

async def send_story(business_conn_id, image_bytes, caption=""):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/sendStory"
        data = aiohttp.FormData()
        data.add_field('business_connection_id', business_conn_id)
        data.add_field('content', '{"type": "photo"}')
        data.add_field('caption', caption)
        data.add_field('active_period', '86400')
        data.add_field('photo', image_bytes, filename="story.jpg", content_type="image/jpeg")
        async with session.post(url, data=data) as response:
            return await response.json()

async def get_updates(offset=None):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/getUpdates"
        params = {"timeout": 30, "allowed_updates": ["message", "callback_query", "business_connection"]}
        if offset:
            params["offset"] = offset
        async with session.get(url, params=params) as response:
            return await response.json()

async def handle_update(update):
    # Обработка business_connection
    if "business_connection" in update:
        conn = update["business_connection"]
        business_connections[conn["user"]["id"]] = conn["id"]
        logging.info(f"Business connection ID: {conn['id']}")
        await send_message(conn["user"]["id"], "✅ Бот подключен к Telegram Business! Теперь пришли фото.")

    # Обработка сообщений
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text", "")

        if text == "/start":
            await send_message(chat_id, "🌟 Привет! Пришли мне фото, и я выложу его в историю.")
        
        if "photo" in msg:
            # Берем последнее фото
            photo = msg["photo"][-1]
            file_id = photo["file_id"]
            
            # Получаем путь к файлу
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{API_URL}/getFile?file_id={file_id}") as resp:
                    file_info = await resp.json()
                    file_path = file_info["result"]["file_path"]
            
            # Скачиваем фото
            async with aiohttp.ClientSession() as session:
                async with session.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}") as resp:
                    image_bytes = await resp.read()
            
            # Отправляем кнопки выбора сетки
            keyboard = {
                "inline_keyboard": [
                    [{"text": "Сетка 2x3 🧩", "callback_data": "grid_2x3"},
                     {"text": "Сетка 3x3 🧩", "callback_data": "grid_3x3"}],
                    [{"text": "Сетка 4x4 🧩", "callback_data": "grid_4x4"}]
                ]
            }
            
            # Сохраняем фото в памяти (по chat_id)
            business_connections[f"photo_{chat_id}"] = image_bytes
            
            async with aiohttp.ClientSession() as session:
                url = f"{API_URL}/sendMessage"
                payload = {
                    "chat_id": chat_id,
                    "text": "Фото получено! Выбери сетку:",
                    "reply_markup": keyboard
                }
                await session.post(url, json=payload)

    # Обработка нажатий на кнопки
    if "callback_query" in update:
        cb = update["callback_query"]
        data = cb["data"]
        chat_id = cb["message"]["chat"]["id"]
        user_id = cb["from"]["id"]

        if data.startswith("grid_"):
            grid_str = data.replace("grid_", "")
            cols, rows = map(int, grid_str.split("x"))
            
            image_bytes = business_connections.get(f"photo_{chat_id}")
            if not image_bytes:
                await send_message(chat_id, "Сначала пришли фото!")
                return
            
            business_conn_id = business_connections.get(user_id)
            if not business_conn_id:
                await send_message(chat_id, "⚠️ Бот не видит подключение к Business. Переподключи меня в настройках.")
                return
            
            img = Image.open(io.BytesIO(image_bytes))
            pieces = cut_image(img, cols, rows, border=3)
            total = len(pieces)
            
            await send_message(chat_id, f"🧩 Нарезано {total} кусков! Начинаю выкладывать в историю... 🚀")
            
            for i, (idx, piece) in enumerate(reversed(pieces)):
                try:
                    story_piece = make_story_format(piece)
                    buf = image_to_bytes(story_piece)
                    res = await send_story(business_conn_id, buf, caption=f"{idx}/{total}")
                    
                    if res.get("ok"):
                        await send_message(chat_id, f"✅ История {idx}/{total} выложена! 🎉")
                    else:
                        await send_message(chat_id, f"❌ Ошибка: {res.get('description')}")
                        break
                    
                    await asyncio.sleep(1.5)
                except Exception as e:
                    await send_message(chat_id, f"❌ Ошибка: {e}")
                    break
            
            await send_message(chat_id, "🎉 Готово! Все истории выложены!")

async def main():
    offset = None
    logging.info("Бот запущен на чистом aiohttp!")
    while True:
        try:
            updates = await get_updates(offset)
            if updates.get("ok"):
                for update in updates["result"]:
                    await handle_update(update)
                    offset = update["update_id"] + 1
        except Exception as e:
            logging.error(f"Ошибка в главном цикле: {e}")
            await asyncio.sleep(1)

if __name__ == "__main__":
    asyncio.run(main())
