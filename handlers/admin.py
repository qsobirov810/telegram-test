from __future__ import annotations

import html
import io

from aiogram import F, Router
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message, TelegramObject

from config import Config
from database import Database
from keyboards import (
    admin_confirm_delete_kb,
    admin_correct_option_kb,
    admin_edit_test_kb,
    admin_panel_kb,
    admin_shuffle_choice_kb,
    admin_test_manage_kb,
    cancel_kb,
    main_menu_kb,
    tests_list_kb,
)
from utils.excel import (
    export_results_excel,
    generate_sample_template,
    parse_questions_file,
)


class IsAdmin(BaseFilter):
    async def __call__(self, event: TelegramObject, config: Config) -> bool:
        user = getattr(event, "from_user", None)
        return bool(user and user.id in config.admin_ids)


router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class NewTestFSM(StatesGroup):
    title = State()
    time_limit = State()
    shuffle = State()


class AddQuestionFSM(StatesGroup):
    question_text = State()
    option_a = State()
    option_b = State()
    option_c = State()
    option_d = State()
    correct = State()
    explanation = State()


class UploadQuestionsFSM(StatesGroup):
    waiting_file = State()


class EditTestFSM(StatesGroup):
    title = State()
    time_limit = State()


def _test_detail_text(test: dict) -> str:
    status = "🟢 Faol" if test["is_active"] else "🔴 Nofaol"
    q_sec = test.get("question_time_seconds", 60)
    if q_sec > 0:
        time_txt = f"{q_sec} soniya ({q_sec // 60} daq)" if q_sec % 60 == 0 else f"{q_sec} soniya"
    else:
        time_txt = "Cheklanmagan"
    shuffle_txt = "Ha" if test["shuffle_questions"] else "Yo'q"
    return (
        f"📘 <b>{html.escape(test['title'])}</b>\n\n"
        f"Holati: <b>{status}</b>\n"
        f"Savollar soni: <b>{test['question_count']} ta</b>\n"
        f"Har bir savol vaqti: <b>{time_txt}</b>\n"
        f"Aralashtirish: <b>{shuffle_txt}</b>"
    )


@router.message(F.text == "❌ Bekor qilish")
async def cancel_admin_action(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Amal bekor qilindi.",
        reply_markup=main_menu_kb(is_admin=True),
    )


@router.message(F.text == "⚙️ Admin panel")
async def open_admin_panel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "⚙️ <b>Admin panel</b>\nKerakli bo'limni tanlang:",
        reply_markup=admin_panel_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_new_test")
async def start_new_test(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NewTestFSM.title)
    await callback.message.answer(
        "📝 Yangi mavzu nomini kiriting (masalan: <i>1-mavzu: Kirish</i>):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(NewTestFSM.title)
async def process_new_test_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if len(title) < 2:
        await message.answer("Test nomi kamida 2 ta belgidan iborat bo'lishi kerak. Qaytadan kiriting:")
        return
    await state.update_data(title=title)
    await state.set_state(NewTestFSM.time_limit)
    await message.answer(
        "⏱ Har bir savol uchun vaqt chegarasini soniyada kiriting "
        "(masalan: <b>60</b> — 1 daqiqa; cheklovsiz bo'lsa <b>0</b> yozing):",
        parse_mode="HTML",
    )


@router.message(NewTestFSM.time_limit)
async def process_new_test_time(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Iltimos, faqat musbat son yoki 0 kiriting:")
        return
    await state.update_data(time_limit=int(raw))
    await state.set_state(NewTestFSM.shuffle)
    await message.answer(
        "🔀 Savol va javob variantlari har bir o'quvchi uchun aralashtirilsinmi?",
        reply_markup=admin_shuffle_choice_kb(),
    )


@router.callback_query(NewTestFSM.shuffle, F.data.startswith("new_shuffle:"))
async def process_new_test_shuffle(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    shuffle = callback.data.split(":")[1] == "1"
    data = await state.get_data()
    test_id = await db.create_test(
        title=data["title"],
        time_limit_minutes=0,
        shuffle_questions=shuffle,
        shuffle_options=shuffle,
        question_time_seconds=data["time_limit"],
    )
    await state.clear()
    test = await db.get_test(test_id)
    await callback.message.edit_text(
        "✅ <b>Yangi test yaratildi!</b>\n\n" + _test_detail_text(test),
        reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
        parse_mode="HTML",
    )
    await callback.message.answer(
        "Endi savollarni qo'lda yoki Excel/CSV orqali yuklashingiz mumkin.",
        reply_markup=main_menu_kb(is_admin=True),
    )
    await callback.answer()


@router.callback_query(F.data == "adm_list_tests")
async def list_admin_tests(callback: CallbackQuery, db: Database) -> None:
    tests = await db.list_tests(only_active=False)
    if not tests:
        await callback.message.edit_text(
            "Hozircha birorta ham mavzu yaratilmagan.",
            reply_markup=admin_panel_kb(),
        )
        await callback.answer()
        return
    await callback.message.edit_text(
        "📋 <b>Barcha mavzular:</b>\nTahrirlash yoki savol qo'shish uchun mavzuni tanlang:",
        reply_markup=tests_list_kb(tests, is_admin_list=True),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_test:"))
async def view_admin_test(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    if not test:
        await callback.answer("Mavzu topilmadi.", show_alert=True)
        return
    await callback.message.edit_text(
        _test_detail_text(test),
        reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_edit:"))
async def open_edit_test_menu(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    if not test:
        await callback.answer("Mavzu topilmadi.", show_alert=True)
        return
    await callback.message.edit_text(
        "🛠 <b>Mavzuni tahrirlash:</b>\n\n" + _test_detail_text(test),
        reply_markup=admin_edit_test_kb(test_id),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_edit_title:"))
async def start_edit_title(callback: CallbackQuery, state: FSMContext) -> None:
    test_id = int(callback.data.split(":")[1])
    await state.set_state(EditTestFSM.title)
    await state.update_data(test_id=test_id)
    await callback.message.answer("📝 Mavzu uchun yangi nomni kiriting:", reply_markup=cancel_kb())
    await callback.answer()


@router.message(EditTestFSM.title)
async def finish_edit_title(message: Message, state: FSMContext, db: Database) -> None:
    title = (message.text or "").strip()
    if len(title) < 2:
        await message.answer("Mavzu nomi kamida 2 ta belgidan iborat bo'lishi kerak. Qaytadan kiriting:")
        return
    data = await state.get_data()
    test_id = int(data["test_id"])
    await db.update_test(test_id, title=title)
    await state.clear()
    test = await db.get_test(test_id)
    await message.answer("✅ Mavzu nomi yangilandi!", reply_markup=main_menu_kb(is_admin=True))
    if test:
        await message.answer(
            _test_detail_text(test),
            reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm_edit_time:"))
async def start_edit_time(callback: CallbackQuery, state: FSMContext) -> None:
    test_id = int(callback.data.split(":")[1])
    await state.set_state(EditTestFSM.time_limit)
    await state.update_data(test_id=test_id)
    await callback.message.answer(
        "⏱ Har bir savol uchun yangi vaqtni soniyada kiriting (masalan: <b>60</b>; cheklovsiz uchun <b>0</b>):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(EditTestFSM.time_limit)
async def finish_edit_time(message: Message, state: FSMContext, db: Database) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Iltimos, faqat musbat son yoki 0 kiriting:")
        return
    data = await state.get_data()
    test_id = int(data["test_id"])
    await db.update_test(test_id, question_time_seconds=int(raw))
    await state.clear()
    test = await db.get_test(test_id)
    await message.answer("✅ Savol vaqti yangilandi!", reply_markup=main_menu_kb(is_admin=True))
    if test:
        await message.answer(
            _test_detail_text(test),
            reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm_edit_shuffle:"))
async def toggle_edit_shuffle(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    if not test:
        await callback.answer("Mavzu topilmadi.", show_alert=True)
        return
    new_val = not bool(test["shuffle_questions"])
    await db.update_test(test_id, shuffle_questions=new_val, shuffle_options=new_val)
    test = await db.get_test(test_id)
    await callback.message.edit_text(
        "🛠 <b>Mavzuni tahrirlash:</b>\n\n" + _test_detail_text(test),
        reply_markup=admin_edit_test_kb(test_id),
        parse_mode="HTML",
    )
    await callback.answer("Aralashtirish holati o'zgartirildi.")


@router.callback_query(F.data.startswith("adm_toggle:"))
async def toggle_test_status(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    new_state = await db.toggle_test_active(test_id)
    if new_state is None:
        await callback.answer("Test topilmadi.", show_alert=True)
        return
    test = await db.get_test(test_id)
    await callback.message.edit_text(
        _test_detail_text(test),
        reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
        parse_mode="HTML",
    )
    await callback.answer("Holat yangilandi.")


@router.callback_query(F.data.startswith("adm_delete:"))
async def confirm_delete_test(callback: CallbackQuery) -> None:
    test_id = int(callback.data.split(":")[1])
    await callback.message.edit_text(
        "⚠️ Rostdan ham bu testni va unga bog'liq barcha savol hamda natijalarni o'chirmoqchimisiz?",
        reply_markup=admin_confirm_delete_kb(test_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_delete_yes:"))
async def delete_test_confirmed(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    await db.delete_test(test_id)
    tests = await db.list_tests(only_active=False)
    if tests:
        await callback.message.edit_text(
            "🗑 Test o'chirildi.\n\n📋 <b>Barcha testlar:</b>",
            reply_markup=tests_list_kb(tests, is_admin_list=True),
            parse_mode="HTML",
        )
    else:
        await callback.message.edit_text(
            "🗑 Test o'chirildi. Hozircha testlar qolmadi.",
            reply_markup=admin_panel_kb(),
        )
    await callback.answer("O'chirildi.")


@router.callback_query(F.data.startswith("adm_add_q:"))
async def start_add_question(callback: CallbackQuery, state: FSMContext) -> None:
    test_id = int(callback.data.split(":")[1])
    await state.set_state(AddQuestionFSM.question_text)
    await state.update_data(test_id=test_id)
    await callback.message.answer(
        "✏️ Savol matnini kiriting:",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


@router.message(AddQuestionFSM.question_text)
async def add_q_text(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text:
        await message.answer("Savol matni bo'sh bo'lmasligi kerak:")
        return
    await state.update_data(question_text=text)
    await state.set_state(AddQuestionFSM.option_a)
    await message.answer("<b>A</b> variantni kiriting:", parse_mode="HTML")


@router.message(AddQuestionFSM.option_a)
async def add_q_a(message: Message, state: FSMContext) -> None:
    await state.update_data(option_a=(message.text or "").strip())
    await state.set_state(AddQuestionFSM.option_b)
    await message.answer("<b>B</b> variantni kiriting:", parse_mode="HTML")


@router.message(AddQuestionFSM.option_b)
async def add_q_b(message: Message, state: FSMContext) -> None:
    await state.update_data(option_b=(message.text or "").strip())
    await state.set_state(AddQuestionFSM.option_c)
    await message.answer("<b>C</b> variantni kiriting:", parse_mode="HTML")


@router.message(AddQuestionFSM.option_c)
async def add_q_c(message: Message, state: FSMContext) -> None:
    await state.update_data(option_c=(message.text or "").strip())
    await state.set_state(AddQuestionFSM.option_d)
    await message.answer("<b>D</b> variantni kiriting:", parse_mode="HTML")


@router.message(AddQuestionFSM.option_d)
async def add_q_d(message: Message, state: FSMContext) -> None:
    await state.update_data(option_d=(message.text or "").strip())
    await state.set_state(AddQuestionFSM.correct)
    await message.answer(
        "✅ To'g'ri javob qaysi variant?",
        reply_markup=admin_correct_option_kb(),
    )


@router.callback_query(AddQuestionFSM.correct, F.data.startswith("new_q_correct:"))
async def add_q_correct(callback: CallbackQuery, state: FSMContext) -> None:
    correct = callback.data.split(":")[1]
    await state.update_data(correct_option=correct)
    await state.set_state(AddQuestionFSM.explanation)
    await callback.message.answer(
        "💡 To'g'ri javob uchun <b>izoh</b> yozing (izoh kerak bo'lmasa <b>-</b> yuboring):",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(AddQuestionFSM.explanation)
async def add_q_finish(message: Message, state: FSMContext, db: Database) -> None:
    raw_exp = (message.text or "").strip()
    explanation = "" if raw_exp == "-" else raw_exp
    data = await state.get_data()
    test_id = int(data["test_id"])
    await db.add_question(
        test_id=test_id,
        question_text=data["question_text"],
        option_a=data["option_a"],
        option_b=data["option_b"],
        option_c=data["option_c"],
        option_d=data["option_d"],
        correct_option=data["correct_option"],
        explanation=explanation,
    )
    await state.clear()
    test = await db.get_test(test_id)
    await message.answer(
        "✅ Savol saqlandi!",
        reply_markup=main_menu_kb(is_admin=True),
    )
    if test:
        await message.answer(
            _test_detail_text(test),
            reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm_upload_q:"))
async def start_upload_questions(callback: CallbackQuery, state: FSMContext) -> None:
    test_id = int(callback.data.split(":")[1])
    await state.set_state(UploadQuestionsFSM.waiting_file)
    await state.update_data(test_id=test_id)
    await callback.message.answer(
        "📎 <b>.xlsx</b> yoki <b>.csv</b> faylni yuboring.\n"
        "Ustunlar tartibi: <code>Savol | A | B | C | D | To'g'ri javob | Izoh</code>\n"
        "(<i>Izoh ustuni ixtiyoriy</i>)\n\n"
        "Namuna kerak bo'lsa, Admin paneldan <b>Excel shablon yuklab olish</b> tugmasini bosing.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(UploadQuestionsFSM.waiting_file, F.document)
async def process_uploaded_file(message: Message, state: FSMContext, db: Database) -> None:
    doc = message.document
    if not doc or not doc.file_name:
        await message.answer("Iltimos, fayl yuboring.")
        return

    buf = io.BytesIO()
    await message.bot.download(doc, destination=buf)
    file_bytes = buf.getvalue()

    questions, errors = parse_questions_file(file_bytes, doc.file_name)
    data = await state.get_data()
    test_id = int(data["test_id"])

    if not questions:
        err_msg = "\n".join(errors[:5]) if errors else "Savollar topilmadi."
        await message.answer(f"❌ Fayldan savol yuklab bo'lmadi:\n{html.escape(err_msg)}")
        return

    added_count = await db.add_questions_bulk(test_id, questions)
    await state.clear()
    test = await db.get_test(test_id)

    summary = f"✅ <b>{added_count} ta savol</b> muvaffaqiyatli yuklandi!"
    if errors:
        summary += f"\n⚠️ {len(errors)} ta qator xato sababli o'tkazib yuborildi:\n" + "\n".join(
            html.escape(e) for e in errors[:5]
        )

    await message.answer(
        summary,
        reply_markup=main_menu_kb(is_admin=True),
        parse_mode="HTML",
    )
    if test:
        await message.answer(
            _test_detail_text(test),
            reply_markup=admin_test_manage_kb(test_id, bool(test["is_active"])),
            parse_mode="HTML",
        )


@router.message(UploadQuestionsFSM.waiting_file)
async def upload_expected_document(message: Message) -> None:
    await message.answer("Iltimos, .xlsx yoki .csv formatidagi hujjat (fayl) yuboring.")


@router.callback_query(F.data == "adm_template")
async def send_excel_template(callback: CallbackQuery) -> None:
    template_bytes = generate_sample_template()
    doc = BufferedInputFile(template_bytes, filename="savollar_shabloni.xlsx")
    await callback.message.answer_document(
        doc,
        caption="📥 Savollarni yuklash uchun namunaviy Excel shablon.",
    )
    await callback.answer()


@router.callback_query(F.data == "adm_export_all")
async def export_all_results(callback: CallbackQuery, db: Database) -> None:
    rows = await db.get_results_for_export(test_id=None)
    if not rows:
        await callback.answer("Hali natijalar mavjud emas.", show_alert=True)
        return
    xlsx_bytes = export_results_excel(rows, sheet_title="Barcha natijalar")
    doc = BufferedInputFile(xlsx_bytes, filename="barcha_natijalar.xlsx")
    await callback.message.answer_document(
        doc,
        caption=f"📤 Barcha test natijalari ({len(rows)} ta yozuv).",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_export:"))
async def export_test_results(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    rows = await db.get_results_for_export(test_id=test_id)
    if not rows:
        await callback.answer("Bu test bo'yicha hali natijalar yo'q.", show_alert=True)
        return
    title = test["title"] if test else f"Test_{test_id}"
    xlsx_bytes = export_results_excel(rows, sheet_title=title)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in title)[:30]
    doc = BufferedInputFile(xlsx_bytes, filename=f"{safe_name}_natijalar.xlsx")
    await callback.message.answer_document(
        doc,
        caption=f"📤 <b>{html.escape(title)}</b> natijalari ({len(rows)} ta).",
        parse_mode="HTML",
    )
    await callback.answer()
