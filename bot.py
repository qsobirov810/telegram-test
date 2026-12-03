import asyncio
import logging

from aiogram import Bot, Dispatcher

from config import load_config
from database import Database
from handlers import admin, student
from storage import SQLiteStorage


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    config = load_config()
    db = Database(config.db_path)
    await db.init()

    bot = Bot(token=config.bot_token)
    dp = Dispatcher(storage=SQLiteStorage(config.db_path))

    # Inject shared dependencies into all handlers
    dp["config"] = config
    dp["db"] = db

    dp.include_router(admin.router)
    dp.include_router(student.router)

    logging.info("Bot ishga tushmoqda...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
