from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

def main_menu_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="📅 Задание дня", callback_data="task_today")
    b.button(text="📸 Отправить фото", callback_data="submit_photo")
    b.button(text="⭐ Мои звёзды", callback_data="my_stars")
    b.button(text="💳 Вывести (15/25/50)", callback_data="withdraw_menu")
    b.button(text="ℹ️ Информация", callback_data="info")
    b.button(text="🆘 Техподдержка", callback_data="support")
    b.adjust(2, 2, 2)
    return b.as_markup()

def gate_kb(progress: list[int]) -> InlineKeyboardMarkup:
    """
    progress: [0/1, 0/1, 0/1, 0/1] — нажаты ли 4 партнёра
    """
    b = InlineKeyboardBuilder()
    for i in range(4):
        ok = "✅" if progress[i] else "➡️"
        b.button(text=f"{ok} Партнёр {i+1}", callback_data=f"gate_press:{i+1}")
    if all(progress):
        b.button(text="✅ Продолжить", callback_data="gate_continue")
    else:
        b.button(text="🔒 Продолжить", callback_data="gate_locked")
    b.button(text="⬅️ Меню", callback_data="back_main")
    b.adjust(2, 2, 1, 1)
    return b.as_markup()

def task_kb(can_reroll: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="📸 Отправить фото", callback_data="submit_photo")
    if can_reroll:
        b.button(text="🎲 Другое (1 раз)", callback_data="reroll_task")
    b.button(text="⭐ Мои звёзды", callback_data="my_stars")
    b.button(text="⬅️ Меню", callback_data="back_main")
    b.adjust(2, 2)
    return b.as_markup()

def mod_review_kb(sub_id: int, user_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ OK (+1⭐)", callback_data=f"mod_ok:{sub_id}")
    b.button(text="❌ Отказ", callback_data=f"mod_no:{sub_id}")
    b.button(text="🔁 Нужна пересъёмка", callback_data=f"mod_rephoto:{sub_id}")
    b.button(text="🚫 Бан 1 день", callback_data=f"mod_ban1:{user_id}")
    b.button(text="⛔ Бан 3 дня", callback_data=f"mod_ban3:{user_id}")
    b.adjust(2, 1, 2)
    return b.as_markup()

def withdraw_menu_kb(stars: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for amt in (15, 25, 50):
        if stars >= amt:
            b.button(text=f"Вывести {amt}⭐", callback_data=f"withdraw_req:{amt}")
        else:
            b.button(text=f"Вывести {amt}⭐ (нет⭐)", callback_data="noop")
    b.button(text="⬅️ Меню", callback_data="back_main")
    b.adjust(1, 1, 1, 1)
    return b.as_markup()

def mod_withdraw_kb(w_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Одобрить вывод", callback_data=f"w_ok:{w_id}")
    b.button(text="❌ Отклонить", callback_data=f"w_no:{w_id}")
    b.adjust(2)
    return b.as_markup()
