import os
import asyncio
from aiohttp import web
import asyncio
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from config import load_config
import db as DB
from tasks import TASKS
from partners import PARTNER_LINKS
from keyboards import (
    main_menu_kb, gate_kb, task_kb,
    mod_review_kb, withdraw_menu_kb, mod_withdraw_kb
)

PHOTO_COOLDOWN = timedelta(hours=10)

class PhotoState(StatesGroup):
    wait_photo = State()

cfg = load_config()
TZ = ZoneInfo(cfg.tz)
dp = Dispatcher(storage=MemoryStorage())

def is_admin(user_id: int) -> bool:
    return user_id in cfg.admin_ids

def stars_level_text(stars: int) -> str:
    if stars >= 50: return "Gold Nex 🥇"
    if stars >= 25: return "Silver Nex 🥈"
    if stars >= 15: return "Bronze Nex 🥉"
    return "Новичок 🌱"

def cooldown_left_text(left: timedelta) -> str:
    sec = max(0, int(left.total_seconds()))
    h = sec // 3600
    m = (sec % 3600) // 60
    return f"{h}ч {m}м"

async def ensure_today_global_task() -> str:
    today = date.today()
    t = await DB.get_daily_task(today)
    if not t:
        t = random.choice(TASKS)
        await DB.set_daily_task(today, t)
    return t

async def ensure_today_partners() -> list[str]:
    if len(PARTNER_LINKS) < 4:
        raise RuntimeError("В partners.py должно быть минимум 4 ссылки")

    today = date.today()
    saved = await DB.get_daily_partners(today)
    if saved and isinstance(saved, list) and len(saved) == 4:
        return saved

    pool = list(dict.fromkeys(PARTNER_LINKS))
    random.shuffle(pool)
    chosen = pool[:4]
    await DB.set_daily_partners(today, chosen)
    return chosen

def gate_text(progress: list[int]) -> str:
    ok = sum(1 for x in progress if x)
    return (
        "⭐ StarsNex — Доступ к заданию\n\n"
        "Нажми 4 партнёра (просто кнопки) и потом «Продолжить».\n"
        "Без скринов и без проверок.\n\n"
        f"Прогресс: {ok}/4"
    )

async def gate_need(user_id: int) -> bool:
    _, passed = await DB.gate_get(user_id, date.today())
    return passed == 0

async def can_submit_photo_now(user_id: int) -> tuple[bool, str]:
    today = date.today()
    last_sub = await DB.get_last_submission_for_day(user_id, today)
    if last_sub and last_sub[1] == "need_rephoto":
        return True, ""

    last_time = await DB.get_last_submit_at(user_id)
    if last_time is None:
        return True, ""
    now = datetime.utcnow()
    left = (last_time + PHOTO_COOLDOWN) - now
    if left.total_seconds() > 0:
        return False, f"⏳ Можно отправить фото через: {cooldown_left_text(left)}"
    return True, ""

async def get_user_today_task(user_id: int) -> tuple[str, bool]:
    today = date.today()
    global_task = await ensure_today_global_task()
    row = await DB.get_user_day(user_id, today)
    if not row:
        await DB.ensure_user_day(user_id, today, global_task)
        return global_task, True
    task_text = row[2]
    rerolled = int(row[3])
    return task_text, (rerolled == 0)

async def send_gate(m: Message | CallbackQuery, bot: Bot):
    today = date.today()
    partners = await ensure_today_partners()
    progress, _ = await DB.gate_get((m.from_user.id if isinstance(m, CallbackQuery) else m.from_user.id), today)

    text = gate_text(progress) + "\n\n" + "\n".join([f"{i+1}) {p}" for i, p in enumerate(partners)])
    kb = gate_kb(progress)
    if isinstance(m, CallbackQuery):
        await m.message.answer(text, reply_markup=kb)
    else:
        await m.answer(text, reply_markup=kb)

async def push_daily_to_all(bot: Bot):
    user_ids = await DB.all_user_ids()
    today = date.today()

    # выберем партнёров на день
    await ensure_today_partners()
    await ensure_today_global_task()

    # сброс gate на день
    for uid in user_ids:
        await DB.gate_set(uid, today, [0,0,0,0], 0)

    for uid in user_ids:
        if await DB.is_banned(uid):
            continue
        try:
            # короткий пуш
            await bot.send_message(uid, "⭐ StarsNex: новое задание доступно! Нажми /start")
        except Exception:
            pass

# ---------------- START / MENU ----------------

@dp.message(Command("start"))
async def cmd_start(m: Message, bot: Bot):
    await DB.upsert_user(m.from_user.id, m.from_user.username)
    if await DB.is_banned(m.from_user.id):
        await m.answer("⛔ Ты временно заблокирован.")
        return

    # кнопки сразу ✅
    await m.answer(
        "⭐ StarsNex Daily\n"
        "Каждый день — рандом лёгкое задание.\n"
        "Перед заданием: 4 партнёра → Продолжить.\n"
        "Потом фото с надписью StarsNex → MOD → +1⭐.\n\n"
        "Лимит фото: 1 раз каждые 10 часов.",
        reply_markup=main_menu_kb()
    )

@dp.callback_query(F.data == "back_main")
async def cb_back_main(c: CallbackQuery):
    await c.answer()
    await c.message.answer("Меню ⭐ StarsNex", reply_markup=main_menu_kb())

@dp.callback_query(F.data == "info")
async def cb_info(c: CallbackQuery):
    await c.answer()
    await c.message.answer(
        "ℹ️ Информация\n\n"
        "1) Открываешь 4 партнёра (кнопками).\n"
        "2) Получаешь задание дня.\n"
        "3) Отправляешь фото с надписью StarsNex.\n"
        "4) MOD проверяет и даёт +1⭐.\n\n"
        "Вывод: 15 / 25 / 50 ⭐.\n"
        "Лимит фото: раз в 10 часов.",
        reply_markup=main_menu_kb()
    )

@dp.callback_query(F.data == "support")
async def cb_support(c: CallbackQuery):
    await c.answer()
    await c.message.answer(
        "🆘 Техподдержка\n\n"
        f"Напиши сюда: {cfg.support_link}",
        reply_markup=main_menu_kb()
    )

# ---------------- GATE ----------------

@dp.callback_query(F.data == "task_today")
async def cb_task_today(c: CallbackQuery, bot: Bot):
    await c.answer()
    await DB.upsert_user(c.from_user.id, c.from_user.username)
    if await DB.is_banned(c.from_user.id):
        await c.message.answer("⛔ Ты временно заблокирован.")
        return

    if await gate_need(c.from_user.id):
        await send_gate(c, bot)
        return

    task_text, can_reroll = await get_user_today_task(c.from_user.id)
    await c.message.answer(
        f"⭐ StarsNex — Задание дня\n\n{task_text}\n\n📌 На фото должна быть надпись: StarsNex",
        reply_markup=task_kb(can_reroll)
    )

@dp.callback_query(F.data.startswith("gate_press:"))
async def cb_gate_press(c: CallbackQuery, bot: Bot):
    await c.answer()
    today = date.today()
    partners = await ensure_today_partners()

    idx = int(c.data.split(":")[1]) - 1
    idx = max(0, min(3, idx))

    progress, passed = await DB.gate_get(c.from_user.id, today)
    if passed == 1:
        await c.message.answer("✅ Уже открыто. Нажми «Задание дня».", reply_markup=main_menu_kb())
        return

    progress[idx] = 1
    await DB.gate_set(c.from_user.id, today, progress, 0)

    # Отправляем ссылку партнёра (удобно)
    link = partners[idx]
    await c.message.answer(f"➡️ Партнёр {idx+1}:\n{link}")

    # Обновим “панель gate”
    text = gate_text(progress) + "\n\n" + "\n".join([f"{i+1}) {p}" for i, p in enumerate(partners)])
    await c.message.answer(text, reply_markup=gate_kb(progress))

@dp.callback_query(F.data == "gate_locked")
async def cb_gate_locked(c: CallbackQuery):
    await c.answer("Нажми 4 партнёра, потом продолжишь 🙂", show_alert=True)

@dp.callback_query(F.data == "gate_continue")
async def cb_gate_continue(c: CallbackQuery):
    await c.answer()
    today = date.today()
    progress, _ = await DB.gate_get(c.from_user.id, today)
    if not all(progress):
        await c.answer("Сначала 4 партнёра.", show_alert=True)
        return

    await DB.gate_set(c.from_user.id, today, progress, 1)
    task_text, can_reroll = await get_user_today_task(c.from_user.id)
    await c.message.answer("✅ Доступ открыт! Вот задание 👇")
    await c.message.answer(
        f"⭐ StarsNex — Задание дня\n\n{task_text}\n\n📌 На фото должна быть надпись: StarsNex",
        reply_markup=task_kb(can_reroll)
    )

# ---------------- TASK REROLL ----------------

@dp.callback_query(F.data == "reroll_task")
async def cb_reroll(c: CallbackQuery):
    await c.answer()

    if await gate_need(c.from_user.id):
        await c.message.answer("Сначала открой доступ через партнёров (4 кнопки).")
        return

    today = date.today()
    row = await DB.get_user_day(c.from_user.id, today)
    if row and int(row[3]) == 1:
        await c.message.answer("🎲 Реролл уже использован сегодня.")
        return

    current_task, _ = await get_user_today_task(c.from_user.id)
    choices = [t for t in TASKS if t != current_task]
    new_task = random.choice(choices) if choices else current_task
    await DB.set_user_task(c.from_user.id, today, new_task, rerolled=1)

    await c.message.answer(
        f"🎲 Новое задание\n\n{new_task}\n\n📌 На фото должна быть надпись: StarsNex",
        reply_markup=task_kb(False)
    )

# ---------------- STARS / WITHDRAW ----------------

@dp.callback_query(F.data == "my_stars")
async def cb_my_stars(c: CallbackQuery):
    await c.answer()
    s = await DB.get_stars(c.from_user.id)
    await c.message.answer(
        f"⭐ Твои звёзды: {s}/50\nУровень: {stars_level_text(s)}",
        reply_markup=main_menu_kb()
    )

@dp.callback_query(F.data == "withdraw_menu")
async def cb_withdraw_menu(c: CallbackQuery):
    await c.answer()
    s = await DB.get_stars(c.from_user.id)
    await c.message.answer(
        f"💳 Вывод звёзд\nСейчас: {s}⭐\nДоступно: 15 / 25 / 50",
        reply_markup=withdraw_menu_kb(s)
    )

@dp.callback_query(F.data == "noop")
async def cb_noop(c: CallbackQuery):
    await c.answer("Недостаточно звёзд.", show_alert=True)

@dp.callback_query(F.data.startswith("withdraw_req:"))
async def cb_withdraw_req(c: CallbackQuery, bot: Bot):
    await c.answer()
    amt = int(c.data.split(":")[1])
    if amt not in (15, 25, 50):
        await c.message.answer("❌ Неверная сумма.")
        return

    s = await DB.get_stars(c.from_user.id)
    if s < amt:
        await c.message.answer("❌ Недостаточно звёзд.")
        return

    if cfg.mod_chat_id == 0:
        await c.message.answer("⚠️ MOD_CHAT_ID=0. Впиши MOD_CHAT_ID в .env")
        return

    w_id = await DB.create_withdrawal(c.from_user.id, amt)
    username = ("@" + c.from_user.username) if c.from_user.username else "(no username)"

    text = (
        f"💳 StarsNex MOD — Вывод #{w_id}\n"
        f"Пользователь: {c.from_user.full_name} {username}\n"
        f"user_id: {c.from_user.id}\n"
        f"Запрошено: {amt}⭐\n"
        f"Сейчас ⭐: {s}\n\n"
        f"Если одобряешь — бот спишет {amt}⭐."
    )
    await bot.send_message(cfg.mod_chat_id, text, reply_markup=mod_withdraw_kb(w_id))
    await c.message.answer("📨 Заявка на вывод отправлена. Жди ✅/❌.", reply_markup=main_menu_kb())

@dp.callback_query(F.data.startswith("w_ok:"))
async def w_ok(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()

    w_id = int(c.data.split(":")[1])
    w = await DB.get_withdrawal(w_id)
    if not w or w[3] != "pending":
        await c.message.answer("Уже обработано/не найдено.")
        return

    user_id = int(w[1])
    amt = int(w[2])
    s = await DB.get_stars(user_id)
    if s < amt:
        await DB.set_withdrawal_status(w_id, "failed_not_enough")
        await bot.send_message(user_id, "❌ StarsNex: вывод отклонён (не хватает звёзд).")
        await c.message.answer("⚠️ Не хватает звёзд.")
        return

    await DB.add_stars(user_id, -amt)
    await DB.set_withdrawal_status(w_id, "approved")
    new_s = await DB.get_stars(user_id)
    await bot.send_message(user_id, f"✅ StarsNex: вывод одобрен!\nСписано: {amt}⭐\nОсталось: {new_s}⭐")
    await c.message.answer(f"✅ Одобрено. Списано {amt}⭐ у {user_id}.")

@dp.callback_query(F.data.startswith("w_no:"))
async def w_no(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()

    w_id = int(c.data.split(":")[1])
    w = await DB.get_withdrawal(w_id)
    if not w or w[3] != "pending":
        await c.message.answer("Уже обработано/не найдено.")
        return

    await DB.set_withdrawal_status(w_id, "rejected")
    user_id = int(w[1])
    await bot.send_message(user_id, "❌ StarsNex: вывод отклонён.")
    await c.message.answer("❌ Отклонено.")

# ---------------- PHOTO SUBMIT + MODERATION ----------------

@dp.callback_query(F.data == "submit_photo")
async def cb_submit_photo(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await DB.upsert_user(c.from_user.id, c.from_user.username)

    if await DB.is_banned(c.from_user.id):
        await c.message.answer("⛔ Ты временно заблокирован.")
        return

    if await gate_need(c.from_user.id):
        await c.message.answer("Сначала открой доступ через партнёров (4 кнопки).")
        return

    await get_user_today_task(c.from_user.id)

    ok, reason = await can_submit_photo_now(c.from_user.id)
    if not ok:
        await c.message.answer(f"❌ Нельзя отправить фото сейчас.\n{reason}")
        return

    await state.set_state(PhotoState.wait_photo)
    await c.message.answer(
        "📸 Отправь ОДНО фото.\n"
        "Важно: на фото должна быть надпись «StarsNex» (лучше на листочке)."
    )

@dp.message(PhotoState.wait_photo, F.photo)
async def on_photo(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    await DB.upsert_user(m.from_user.id, m.from_user.username)

    if await DB.is_banned(m.from_user.id):
        await m.answer("⛔ Ты временно заблокирован.")
        return

    if await gate_need(m.from_user.id):
        await m.answer("Сначала открой доступ через партнёров: /start")
        return

    ok, reason = await can_submit_photo_now(m.from_user.id)
    if not ok:
        await m.answer(f"❌ Нельзя отправить фото сейчас.\n{reason}")
        return

    today = date.today()
    row = await DB.get_user_day(m.from_user.id, today)
    if not row:
        await m.answer("Сначала получи задание: /start")
        return

    if int(row[5]) == 1:
        await m.answer("✅ Сегодня ты уже получил звезду.")
        return

    task_text = row[2]
    photo = m.photo[-1]

    sub_id = await DB.add_submission(m.from_user.id, today, task_text, photo.file_id)
    await DB.mark_submitted(m.from_user.id, today)
    await DB.set_last_submit_at(m.from_user.id, datetime.utcnow())

    if cfg.mod_chat_id == 0:
        await m.answer("⚠️ MOD_CHAT_ID=0. Впиши MOD_CHAT_ID в .env")
        return

    partners = await ensure_today_partners()

    s = await DB.get_stars(m.from_user.id)
    username = ("@" + m.from_user.username) if m.from_user.username else "(no username)"

    caption = (
        f"🛡️ StarsNex MOD\n"
        f"Заявка #{sub_id}\n"
        f"Пользователь: {m.from_user.full_name} {username}\n"
        f"user_id: {m.from_user.id}\n"
        f"Сегодняшние ⭐: {s}\n"
        f"Дата: {today.isoformat()}\n\n"
        f"Задание:\n{task_text}\n\n"
        f"Партнёры дня:\n" + "\n".join([f"{i+1}) {p}" for i,p in enumerate(partners)]) + "\n\n"
        f"⚠️ Проверь, что на фото есть надпись: StarsNex"
    )

    await bot.send_photo(
        cfg.mod_chat_id,
        photo.file_id,
        caption=caption,
        reply_markup=mod_review_kb(sub_id=sub_id, user_id=m.from_user.id)
    )

    await m.answer("📨 Отправлено на проверку. Жди ✅/❌.")

@dp.message(PhotoState.wait_photo)
async def on_not_photo(m: Message):
    await m.answer("Нужно фото 📸. Пришли фото, где видно надпись StarsNex.")

@dp.callback_query(F.data.startswith("mod_ok:"))
async def mod_ok(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()

    sub_id = int(c.data.split(":")[1])
    sub = await DB.get_submission(sub_id)
    if not sub or sub[5] not in ("pending", "need_rephoto"):
        await c.message.answer("Заявка не найдена или уже обработана.")
        return

    user_id = int(sub[1])
    day = date.fromisoformat(sub[2])

    uday = await DB.get_user_day(user_id, day)
    if uday and int(uday[5]) == 1:
        await DB.set_submission_status(sub_id, "accepted_dup")
        await c.message.answer("⚠️ Уже есть ⭐ за день.")
        return

    await DB.set_submission_status(sub_id, "accepted")
    await DB.add_stars(user_id, +1)
    await DB.mark_awarded(user_id, day)

    new_s = await DB.get_stars(user_id)
    await bot.send_message(user_id, f"✅ StarsNex: Принято!\n+1⭐\nТеперь: {new_s}⭐/50\nУровень: {stars_level_text(new_s)}")
    await c.message.answer(f"✅ Выдано +1⭐ пользователю {user_id}.")

@dp.callback_query(F.data.startswith("mod_no:"))
async def mod_no(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()

    sub_id = int(c.data.split(":")[1])
    sub = await DB.get_submission(sub_id)
    if not sub or sub[5] not in ("pending", "need_rephoto"):
        await c.message.answer("Заявка не найдена или уже обработана.")
        return

    await DB.set_submission_status(sub_id, "rejected")
    user_id = int(sub[1])
    await bot.send_message(user_id, "❌ StarsNex: Не принято. Попробуй завтра.")
    await c.message.answer("❌ Отклонено.")

@dp.callback_query(F.data.startswith("mod_rephoto:"))
async def mod_rephoto(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()

    sub_id = int(c.data.split(":")[1])
    sub = await DB.get_submission(sub_id)
    if not sub or sub[5] != "pending":
        await c.message.answer("Заявка не найдена или уже обработана.")
        return

    await DB.set_submission_status(sub_id, "need_rephoto")
    user_id = int(sub[1])
    await bot.send_message(user_id, "🔁 StarsNex: Нужна пересъёмка.\nПришли новое фото, где ЧЁТКО видно «StarsNex».")
    await c.message.answer("🔁 Запрошена пересъёмка.")

@dp.callback_query(F.data.startswith("mod_ban1:"))
async def mod_ban1(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()
    user_id = int(c.data.split(":")[1])
    await DB.set_ban(user_id, 1)
    await bot.send_message(user_id, "🚫 StarsNex: Бан на 1 день.")
    await c.message.answer("🚫 Бан 1 день выдан.")

@dp.callback_query(F.data.startswith("mod_ban3:"))
async def mod_ban3(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.answer()
    user_id = int(c.data.split(":")[1])
    await DB.set_ban(user_id, 3)
    await bot.send_message(user_id, "⛔ StarsNex: Бан на 3 дня.")
    await c.message.answer("⛔ Бан 3 дня выдан.")

# ---------------- MAIN ----------------

async def main():
    await DB.init_db()
    bot = Bot(cfg.bot_token)

    await ensure_today_global_task()
    await ensure_today_partners()

    scheduler = AsyncIOScheduler(timezone=cfg.tz)
    scheduler.add_job(
        push_daily_to_all,
        trigger=CronTrigger(hour=cfg.daily_push_hour, minute=cfg.daily_push_minute),
        args=[bot],
        id="daily_push",
        replace_existing=True
    )
    scheduler.start()
	await start_health_server()

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
async def start_health_server():
    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "8000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

