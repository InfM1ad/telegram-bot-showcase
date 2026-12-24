"""Run as python -m consultant from the repository root."""
import asyncio
from contextlib import suppress
import os
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from .service import Consultant, Model


async def run():
    token, base, name = (os.getenv(k) for k in ("BOT_TOKEN", "LLM_BASE_URL", "LLM_MODEL"))
    if not (token and base and name):
        raise SystemExit("Задайте BOT_TOKEN, LLM_MODEL и LLM_BASE_URL. См. consultant/README.md")
    model = Model(base, os.getenv("LLM_API_KEY"), name)
    service = Consultant("sever.sqlite3", model, int(os.getenv("ADMIN_CHAT_ID") or 0))
    router = Router()

    @router.message(F.chat.type == ChatType.PRIVATE, F.text)
    async def on_text(message: Message):
        result = await service.handle(message.chat.id, message.text, message.message_id)
        if result:
            try:
                await message.answer(result, disable_web_page_preview=True)
            except TelegramAPIError:
                print("Ответ не доставлен.")

    async def reminders(bot):
        while True:
            for chat, text in service.take_due(int(time.time())):
                try:
                    await bot.send_message(chat, text)
                except TelegramAPIError:
                    print("Напоминание не доставлено.")
            await asyncio.sleep(15)

    dp = Dispatcher()
    dp.include_router(router)
    async with Bot(token) as bot:
        timer = asyncio.create_task(reminders(bot))
        try:
            await dp.start_polling(bot, handle_as_tasks=False, close_bot_session=False)
        finally:
            timer.cancel()
            with suppress(asyncio.CancelledError):
                await timer
            service.db.close()


if __name__ == "__main__":
    asyncio.run(run())
