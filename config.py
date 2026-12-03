import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: list[int]
    db_path: str


def load_config() -> Config:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token or bot_token == "your_bot_token_here":
        raise ValueError(
            "BOT_TOKEN topilmadi! .env faylini yarating va @BotFather dan olingan tokenni kiriting."
        )

    raw_admins = os.getenv("ADMIN_IDS", "")
    admin_ids: list[int] = []
    for item in raw_admins.split(","):
        item = item.strip()
        if item.isdigit():
            admin_ids.append(int(item))

    db_path = os.getenv("DB_PATH", "bot.db").strip() or "bot.db"
    return Config(bot_token=bot_token, admin_ids=admin_ids, db_path=db_path)
