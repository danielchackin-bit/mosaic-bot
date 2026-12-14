import asyncio
import io
import os
import logging
import aiohttp
from PIL import Image, ImageDraw

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

logging.basicConfig(level=logging.INFO)

business_connections = {}
user_photos = {}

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

async def api_call(method, payload=None, files=None):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/{method}"
        if files:
            data = aiohttp.FormData()
            for k, v in payload.items():
                data.add_field(k, str(v))
            for k, v in files.items():
                data.add_field(k, v[0], filename=v[1], content_type="image/jpeg")
            async with session.post(url, data=data) as resp:
                return await resp.json()
        else:
            async with session.post(url, json=payload or {}) as resp:
                return await resp.json()

async def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return await api_call("sendMessage", payload)

async def edit_message(chat_id, message_id, text):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"}
    return await api_call("editMessageText", payload)

async def post_story(business_conn_id, image_bytes, caption=""):
    payload = {
        "business_connection_id": business_conn_id,
        "content": '{"type": "photo", "photo": "attach://story_file"}',
        "active_period": 86400,
        "caption": caption,
        "post_to_chat_page": "true",
        "protect_content": "false"
    }
    files = {"story_file": (image_bytes, "story.jpg")}
    return await api_call("postStory", payload, files)

async def get_updates(offset=None):
    async with aiohttp.ClientSession() as session:
        url = f"{API_URL}/getUpdates"
        params = {"timeout": 20, "allowed_updates": ["message", "callback_query", "business_connection"]}
        if offset:
            params["offset"] = offset
        async with session.get(url, params=params) as resp:
            return await resp.json()

async def animate_status(chat_id, msg_id, frames, delay=0.08):
    for frame in frames:
        await edit_message(chat_id, msg_id, frame)
        await asyncio.sleep(delay)

async def handle_update(update):
    # Ловим подключение Business
    if "business_connection" in update:
        conn = update["business_connection"]
        uid = conn["user"]["id"]
        business_connections[uid] = conn["id"]
        logging.info(f"Business connection ID: {conn['id']}")
        await send_message(uid, "✅ <b>Бот подключен к Telegram Business!</b> 🚀\n👑 Создатель: @Arhederia\n\nПришли фото 📸")

    # Сообщения
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        user_id = msg["from"]["id"]
        text = msg.get("text", "")

        # Если сообщение пришло через бизнес-подключение, запоминаем его ID
        if "business_connection_id" in msg:
            business_connections[user_id] = msg["business_connection_id"]

        if text == "/start":
            await send_message(
                chat_id,
                "🌟 <b>Привет! Я делаю мозаику для историй.</b> 🧩\n\n"
                "1️⃣ Пришли мне фото 📸\n"
                "2️⃣ Выбери сетку 🎛️\n"
                "3️⃣ Я сам выложу все куски в твою историю 🚀\n\n"
                "👑 <b>Создатель:</b> @Arhederia"
            )
            if user_id not in business_connections:
                await send_message(chat_id, "⚠️ <i>Пока не вижу Business-подключения. Переподключи меня в Настройках Telegram Business, если ещё не сделал этого.</i>")

        if "photo" in msg:
            photo = msg["photo"][-1]
            file_id = photo["file_id"]
            
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{API_URL}/getFile?file_id={file_id}") as resp:
                    file_info = await resp.json()
                    file_path = file_info["result"]["file_path"]
                async with session.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}") as resp:
                    image_bytes = await resp.read()
            
            user_photos[chat_id] = image_bytes
            
            keyboard = {
                "inline_keyboard": [
                    [{"text": "2x3 🧩", "callback_data": "grid_2x3"},
                     {"text": "3x3 🧩", "callback_data": "grid_3x3"}],
                    [{"text": "4x4 🧩", "callback_data": "grid_4x4"}]
                ]
            }
            await send_message(
                chat_id,
                "📸 <b>Фото получено!</b> Выбирай сетку: 🎛️",
                reply_markup=keyboard
            )

    # Кнопки
    if "callback_query" in update:
        cb = update["callback_query"]
        data = cb["data"]
        chat_id = cb["message"]["chat"]["id"]
        user_id = cb["from"]["id"]
        cb_id = cb["id"]
        msg_id = cb["message"]["message_id"]

        await api_call("answerCallbackQuery", {"callback_query_id": cb_id})

        if data.startswith("grid_"):
            grid_str = data.replace("grid_", "")
            cols, rows = map(int, grid_str.split("x"))
            
            image_bytes = user_photos.get(chat_id)
            if not image_bytes:
                await send_message(chat_id, "⚠️ Сначала пришли фото!")
                return
            
            business_conn_id = business_connections.get(user_id)
            if not business_conn_id:
                await send_message(chat_id, "⚠️ <b>Нет Business-подключения.</b>\nЗайди в Настройки → Telegram Business → Автоматизация чатов, удали и добавь бота заново. 🔄")
                return
            
            status_msg = await api_call("sendMessage", {
                "chat_id": chat_id,
                "text": "✂️ <b>Режем картинку...</b>",
                "parse_mode": "HTML"
            })
            status_id = status_msg["result"]["message_id"]

            img = Image.open(io.BytesIO(image_bytes))
            pieces = cut_image(img, cols, rows, border=3)
            total = len(pieces)

            # Быстрая анимация нарезки
            await animate_status(chat_id, status_id, [
                "✂️ <b>Режем картинку</b> ░░░░░ 0%",
                "✂️ <b>Режем картинку</b> ▓▓░░░ 40%",
                "✂️ <b>Режем картинку</b> ▓▓▓▓░ 80%",
                f"🧩 <b>Нарезано {total} кусков!</b> Начинаем выкладку... 🚀"
            ], delay=0.08)

            for i, (idx, piece) in enumerate(reversed(pieces)):
                try:
                    story_piece = make_story_format(piece)
                    buf = image_to_bytes(story_piece)
                    
                    percent = int(((i + 1) / total) * 100)
                    bar = "▓" * (percent // 10) + "░" * (10 - percent // 10)
                    await edit_message(
                        chat_id, status_id,
                        f"📤 <b>Выкладываем истории:</b>\n{bar} {percent}% ({i+1}/{total}) 🚀"
                    )

                    res = await post_story(business_conn_id, buf, caption="")
                    
                    if res.get("ok"):
                        await send_message(chat_id, f"✅ История {idx}/{total} выложена! 🎉")
                    else:
                        await send_message(chat_id, f"❌ Ошибка: <code>{res.get('description')}</code>")
                        break
                    
                    await asyncio.sleep(0.1)  # Минимальная задержка для скорости
                except Exception as e:
                    await send_message(chat_id, f"❌ Ошибка: <code>{e}</code>")
                    break
            
            await edit_message(
                chat_id, status_id,
                f"🎉 <b>Готово! Все {total} историй выложены!</b> ✨\n"
                f"👑 <b>Создатель:</b> @Arhederia"
            )

async def main():
    offset = None
    logging.info("🚀 Бот запущен!")
    while True:
        try:
            updates = await get_updates(offset)
            if updates.get("ok"):
                for update in updates["result"]:
                    await handle_update(update)
                    offset = update["update_id"] + 1
        except Exception as e:
            logging.error(f"Ошибка: {e}")
            await asyncio.sleep(1)

if __name__ == "__main__":
    asyncio.run(main())
