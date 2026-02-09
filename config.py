import os
from dataclasses import dataclass
from dotenv import load_dotenv

@dataclass
class Config:
    bot_token: str
    admin_ids: list[int]
    mod_chat_id: int
    tz: str
    daily_push_hour: int
    daily_push_minute: int
    support_link: str

def load_config() -> Config:
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is empty in .env")

    admin_raw = os.getenv("ADMIN_IDS", "").strip()
    admin_ids = []
    if admin_raw:
        admin_ids = [int(x.strip()) for x in admin_raw.split(",") if x.strip().isdigit()]

    mod_chat_id = int(os.getenv("MOD_CHAT_ID", "0").strip() or "0")
    tz = os.getenv("TZ", "Europe/Minsk").strip()
    daily_push_hour = int(os.getenv("DAILY_PUSH_HOUR", "12").strip() or "12")
    daily_push_minute = int(os.getenv("DAILY_PUSH_MINUTE", "0").strip() or "0")

    support_link = os.getenv("SUPPORT_LINK", "https://t.me/your_support").strip()

    return Config(
        bot_token=bot_token,
        admin_ids=admin_ids,
        mod_chat_id=mod_chat_id,
        tz=tz,
        daily_push_hour=daily_push_hour,
        daily_push_minute=daily_push_minute,
        support_link=support_link,
    )
