from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="📝 Testlar"), KeyboardButton(text="📊 Mening natijalarim")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="⚙️ Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Bekor qilish")]],
        resize_keyboard=True,
    )


def tests_list_kb(
    tests: list[dict[str, Any]],
    is_admin_list: bool = False,
    total_active_questions: int = 0,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if not is_admin_list and total_active_questions > 0:
        builder.row(
            InlineKeyboardButton(
                text=f"🎲 Aralash test (barcha mavzulardan | {total_active_questions} savol)",
                callback_data="stu_random_test",
            )
        )
    prefix = "adm_test:" if is_admin_list else "stu_test:"
    for t in tests:
        status_icon = ""
        if is_admin_list:
            status_icon = "🟢 " if t["is_active"] else "🔴 "
        q_sec = t.get("question_time_seconds", 60)
        if q_sec > 0:
            time_txt = f"{q_sec // 60} daq/savol" if q_sec % 60 == 0 else f"{q_sec} s/savol"
        else:
            time_txt = "cheksiz"
        label = f"{status_icon}{t['title']} ({t['question_count']} savol | {time_txt})"
        builder.row(InlineKeyboardButton(text=label, callback_data=f"{prefix}{t['id']}"))
    return builder.as_markup()


def student_test_start_kb(test_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🚀 Testni boshlash", callback_data=f"start_test:{test_id}")
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ Orqaga", callback_data="stu_back_tests")
    )
    return builder.as_markup()


def question_options_kb(attempt_id: int, q_index: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="A", callback_data=f"ans:{attempt_id}:{q_index}:A"),
        InlineKeyboardButton(text="B", callback_data=f"ans:{attempt_id}:{q_index}:B"),
        InlineKeyboardButton(text="C", callback_data=f"ans:{attempt_id}:{q_index}:C"),
        InlineKeyboardButton(text="D", callback_data=f"ans:{attempt_id}:{q_index}:D"),
    )
    builder.row(
        InlineKeyboardButton(text="🏁 Testni yakunlash", callback_data=f"finish_early:{attempt_id}")
    )
    return builder.as_markup()


def question_feedback_kb(selected: str, is_correct: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    buttons = []
    for letter in ("A", "B", "C", "D"):
        if letter == selected:
            label = f"🟢 {letter}" if is_correct else f"🔴 {letter}"
        else:
            label = letter
        buttons.append(InlineKeyboardButton(text=label, callback_data="noop"))
    builder.row(*buttons)
    return builder.as_markup()


def admin_panel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ Yangi mavzu yaratish", callback_data="adm_new_test"))
    builder.row(InlineKeyboardButton(text="📋 Mavzularni boshqarish", callback_data="adm_list_tests"))
    builder.row(InlineKeyboardButton(text="📥 Excel shablon yuklab olish", callback_data="adm_template"))
    builder.row(InlineKeyboardButton(text="📤 Barcha natijalar (Excel)", callback_data="adm_export_all"))
    return builder.as_markup()


def admin_test_manage_kb(test_id: int, is_active: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    toggle_text = "🔴 Nofaol qilish" if is_active else "🟢 Faol qilish"
    builder.row(InlineKeyboardButton(text="✏️ Savol qo'shish (qo'lda)", callback_data=f"adm_add_q:{test_id}"))
    builder.row(InlineKeyboardButton(text="📎 Excel / CSV dan yuklash", callback_data=f"adm_upload_q:{test_id}"))
    builder.row(InlineKeyboardButton(text="🛠 Mavzuni tahrirlash", callback_data=f"adm_edit:{test_id}"))
    builder.row(InlineKeyboardButton(text=toggle_text, callback_data=f"adm_toggle:{test_id}"))
    builder.row(InlineKeyboardButton(text="📤 Natijalar (Excel)", callback_data=f"adm_export:{test_id}"))
    builder.row(InlineKeyboardButton(text="🗑 Mavzuni o'chirish", callback_data=f"adm_delete:{test_id}"))
    builder.row(InlineKeyboardButton(text="⬅️ Mavzular ro'yxati", callback_data="adm_list_tests"))
    return builder.as_markup()


def admin_edit_test_kb(test_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📝 Nomini o'zgartirish", callback_data=f"adm_edit_title:{test_id}"))
    builder.row(InlineKeyboardButton(text="⏱ Savol vaqtini o'zgartirish", callback_data=f"adm_edit_time:{test_id}"))
    builder.row(InlineKeyboardButton(text="🔀 Aralashtirishni yoqish/o'chirish", callback_data=f"adm_edit_shuffle:{test_id}"))
    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"adm_test:{test_id}"))
    return builder.as_markup()


def admin_shuffle_choice_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Ha (tavsiya etiladi)", callback_data="new_shuffle:1"),
        InlineKeyboardButton(text="❌ Yo'q", callback_data="new_shuffle:0"),
    )
    return builder.as_markup()


def admin_correct_option_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="A", callback_data="new_q_correct:A"),
        InlineKeyboardButton(text="B", callback_data="new_q_correct:B"),
        InlineKeyboardButton(text="C", callback_data="new_q_correct:C"),
        InlineKeyboardButton(text="D", callback_data="new_q_correct:D"),
    )
    return builder.as_markup()


def admin_confirm_delete_kb(test_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Ha, o'chirish", callback_data=f"adm_delete_yes:{test_id}"),
        InlineKeyboardButton(text="❌ Yo'q", callback_data=f"adm_test:{test_id}"),
    )
    return builder.as_markup()
