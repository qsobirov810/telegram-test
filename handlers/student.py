from __future__ import annotations

import asyncio
import html
import random
import time
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import Config
from database import Database
from keyboards import (
    cancel_kb,
    main_menu_kb,
    question_feedback_kb,
    question_options_kb,
    student_test_start_kb,
    tests_list_kb,
)

router = Router()

# Active background timer tasks and locks keyed by attempt_id
_timer_tasks: dict[int, asyncio.Task[None]] = {}
_attempt_locks: dict[int, asyncio.Lock] = {}


def _get_attempt_lock(attempt_id: int) -> asyncio.Lock:
    lock = _attempt_locks.get(attempt_id)
    if lock is None:
        lock = asyncio.Lock()
        _attempt_locks[attempt_id] = lock
    return lock


def _cancel_timer(attempt_id: int) -> None:
    task = _timer_tasks.pop(attempt_id, None)
    if task and not task.done():
        task.cancel()


class TestSession(StatesGroup):
    in_progress = State()


class RandomTestSetup(StatesGroup):
    waiting_count = State()


def _format_mm_ss(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    return f"{mins:02d}:{secs:02d}"


def _build_question_payload(
    raw_q: dict[str, Any], shuffle_options: bool
) -> dict[str, Any]:
    pairs = [
        ("A", raw_q["option_a"]),
        ("B", raw_q["option_b"]),
        ("C", raw_q["option_c"]),
        ("D", raw_q["option_d"]),
    ]
    correct_text = dict(pairs)[raw_q["correct_option"]]
    if shuffle_options:
        random.shuffle(pairs)

    letters = ["A", "B", "C", "D"]
    mapped_options = {letters[i]: pairs[i][1] for i in range(4)}
    new_correct = next(letters[i] for i in range(4) if pairs[i][1] == correct_text)

    return {
        "question_id": raw_q["id"],
        "question_text": raw_q["question_text"],
        "options": mapped_options,
        "correct_option": new_correct,
        "explanation": (raw_q.get("explanation") or "").strip(),
    }


def _render_question_text(
    q_data: dict[str, Any],
    index: int,
    total: int,
    question_time_seconds: int,
    notice: str = "",
) -> str:
    timer_line = ""
    if question_time_seconds > 0:
        timer_line = f"⏱ Ushbu savol uchun vaqt: <b>{_format_mm_ss(question_time_seconds)}</b>\n"

    notice_block = f"{notice}\n\n" if notice else ""
    opts = q_data["options"]
    return (
        f"{notice_block}"
        f"📌 <b>Savol {index + 1} / {total}</b>\n"
        f"{timer_line}\n"
        f"{html.escape(q_data['question_text'])}\n\n"
        f"<b>A)</b> {html.escape(opts['A'])}\n"
        f"<b>B)</b> {html.escape(opts['B'])}\n"
        f"<b>C)</b> {html.escape(opts['C'])}\n"
        f"<b>D)</b> {html.escape(opts['D'])}"
    )


def _chunk_review_blocks(blocks: list[str], max_len: int = 3500) -> list[str]:
    chunks: list[str] = []
    current = ""
    for block in blocks:
        candidate = f"{current}\n\n{block}" if current else block
        if len(candidate) > max_len and current:
            chunks.append(current)
            current = block
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


async def _send_review_chunks(bot: Any, chat_id: int, chunks: list[str]) -> None:
    for chunk in chunks:
        await bot.send_message(chat_id=chat_id, text=chunk, parse_mode="HTML")


async def _finalize_attempt(
    db: Database,
    state: FSMContext,
    attempt_id: int,
    status: str = "completed",
) -> tuple[str, list[str]]:
    _cancel_timer(attempt_id)
    _attempt_locks.pop(attempt_id, None)

    data = await state.get_data()
    score: int = data.get("score", 0)
    questions: list[dict[str, Any]] = data.get("questions", [])
    started_ts: float = data.get("started_ts", time.time())
    review_items: list[dict[str, Any]] = data.get("review_items", [])
    test_title: str = data.get("test_title", "Test")

    total = len(questions)
    duration = max(0, int(time.time() - started_ts))

    await db.finish_attempt(
        attempt_id=attempt_id,
        score=score,
        duration_seconds=duration,
        status=status,
    )
    await state.clear()

    percent = round((score / total) * 100, 1) if total > 0 else 0.0
    header = "⏰ <b>Vaqt tugadi!</b>" if status == "timeout" else "🏁 <b>Test yakunlandi!</b>"

    summary_lines = [
        header,
        "",
        f"📘 <b>Test:</b> {html.escape(test_title)}",
        f"✅ <b>To'g'ri javoblar:</b> {score} / {total} ({percent}%)",
        f"⏱ <b>Sarflangan vaqt:</b> {_format_mm_ss(duration)}",
    ]

    review_blocks: list[str] = []
    if review_items:
        for idx, item in enumerate(review_items, start=1):
            q_txt = html.escape(item["question_text"])
            sel_txt = html.escape(item["selected"])
            cor_txt = html.escape(item["correct"])
            if item["is_correct"]:
                block = f"<b>{idx}.</b> {q_txt}\n   Siz: 🟢 <b>{sel_txt}</b>"
            else:
                block = (
                    f"<b>{idx}.</b> {q_txt}\n"
                    f"   Siz: 🔴 <b>{sel_txt}</b>\n"
                    f"   To'g'ri javob: ✅ <b>{cor_txt}</b>"
                )
            if item.get("explanation"):
                block += f"\n   💡 <i>Izoh: {html.escape(item['explanation'])}</i>"
            review_blocks.append(block)

    chunks = _chunk_review_blocks(review_blocks)
    if chunks:
        chunks[0] = "📋 <b>Barcha savollar tahlili:</b>\n\n" + chunks[0]

    return "\n".join(summary_lines), chunks


def _schedule_question_timer(
    bot: Any,
    chat_id: int,
    message_id: int,
    db: Database,
    state: FSMContext,
    attempt_id: int,
    q_index: int,
    delay_seconds: int,
    notice: str = "",
) -> None:
    _cancel_timer(attempt_id)
    if delay_seconds <= 0:
        return
    _timer_tasks[attempt_id] = asyncio.create_task(
        _question_timer_worker(
            bot=bot,
            chat_id=chat_id,
            message_id=message_id,
            db=db,
            state=state,
            attempt_id=attempt_id,
            q_index=q_index,
            delay_seconds=delay_seconds,
            notice=notice,
        )
    )


async def _record_and_advance(
    bot: Any,
    chat_id: int,
    message_id: int,
    db: Database,
    state: FSMContext,
    attempt_id: int,
    q_index: int,
    selected: str | None,
) -> tuple[bool, str, list[str]]:
    """Record answer (or timeout if selected is None) and advance to next question or finish.
    Returns (finished, rendered_text, review_chunks).
    """
    data = await state.get_data()
    questions: list[dict[str, Any]] = data["questions"]
    current_q = questions[q_index]
    is_correct = selected is not None and selected == current_q["correct_option"]

    await db.save_attempt_answer(
        attempt_id=attempt_id,
        question_id=current_q["question_id"],
        selected_option=selected,
        is_correct=is_correct,
    )

    score = data.get("score", 0) + (1 if is_correct else 0)
    review_items: list[dict[str, Any]] = data.get("review_items", [])
    if selected is None:
        selected_label = "⏰ Vaqt tugadi (belgilanmadi)"
    else:
        selected_label = f"{selected}) {current_q['options'][selected]}"

    review_items.append(
        {
            "question_text": current_q["question_text"],
            "selected": selected_label,
            "correct": f"{current_q['correct_option']}) {current_q['options'][current_q['correct_option']]}",
            "is_correct": is_correct,
            "explanation": current_q.get("explanation", ""),
        }
    )

    next_index = q_index + 1
    await state.update_data(score=score, review_items=review_items, current_index=next_index)

    if next_index >= len(questions):
        summary, chunks = await _finalize_attempt(db, state, attempt_id, status="completed")
        if selected is None:
            summary = "⏰ <b>Oxirgi savolga vaqt tugadi (xato hisoblandi).</b>\n\n" + summary
        return True, summary, chunks

    q_time = int(data.get("question_time_seconds", 60))
    notice = "⏰ <i>Oldingi savolga vaqt tugadi (xato hisoblandi).</i>" if selected is None else ""
    next_q = questions[next_index]
    text = _render_question_text(next_q, next_index, len(questions), q_time, notice=notice)
    _schedule_question_timer(
        bot, chat_id, message_id, db, state, attempt_id, next_index, q_time, notice=notice
    )
    return False, text, []


async def _question_timer_worker(
    bot: Any,
    chat_id: int,
    message_id: int,
    db: Database,
    state: FSMContext,
    attempt_id: int,
    q_index: int,
    delay_seconds: int,
    notice: str = "",
) -> None:
    try:
        tick_interval = 5
        deadline_ts = time.monotonic() + delay_seconds

        while True:
            remaining = max(0, int(round(deadline_ts - time.monotonic())))
            if remaining <= 0:
                break
            sleep_for = min(tick_interval, remaining)
            await asyncio.sleep(sleep_for)

            remaining = max(0, int(round(deadline_ts - time.monotonic())))
            if remaining <= 0:
                break

            async with _get_attempt_lock(attempt_id):
                if await state.get_state() != TestSession.in_progress:
                    return
                data = await state.get_data()
                if (
                    data.get("attempt_id") != attempt_id
                    or data.get("current_index") != q_index
                    or data.get("transitioning")
                ):
                    return
                questions: list[dict[str, Any]] = data["questions"]
                q_data = questions[q_index]
                live_text = _render_question_text(
                    q_data, q_index, len(questions), remaining, notice=notice
                )
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=live_text,
                        reply_markup=question_options_kb(attempt_id, q_index),
                        parse_mode="HTML",
                    )
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after)
                except TelegramBadRequest:
                    pass

        chunks: list[str] = []
        async with _get_attempt_lock(attempt_id):
            if await state.get_state() != TestSession.in_progress:
                return
            data = await state.get_data()
            if (
                data.get("attempt_id") != attempt_id
                or data.get("current_index") != q_index
                or data.get("transitioning")
            ):
                return

            finished, text, chunks = await _record_and_advance(
                bot=bot,
                chat_id=chat_id,
                message_id=message_id,
                db=db,
                state=state,
                attempt_id=attempt_id,
                q_index=q_index,
                selected=None,
            )
            markup = None if finished else question_options_kb(attempt_id, q_index + 1)
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=markup,
                parse_mode="HTML",
            )
        if chunks:
            await _send_review_chunks(bot, chat_id, chunks)
    except asyncio.CancelledError:
        pass


@router.message(CommandStart())
async def cmd_start(message: Message, db: Database, config: Config, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    if user:
        await db.upsert_user(user.id, user.full_name, user.username)
        is_admin = user.id in config.admin_ids
        username_note = f"@{user.username}" if user.username else "yo'q"
        await message.answer(
            f"Assalomu alaykum, <b>{html.escape(user.full_name)}</b>!\n"
            f"Telegram username: <code>{html.escape(username_note)}</code>\n\n"
            "Test topshirish uchun quyidagi menyudan <b>📝 Testlar</b> tugmasini bosing.",
            reply_markup=main_menu_kb(is_admin=is_admin),
            parse_mode="HTML",
        )


@router.message(F.text == "📝 Testlar")
async def show_active_tests(message: Message, db: Database) -> None:
    if message.from_user:
        await db.upsert_user(
            message.from_user.id, message.from_user.full_name, message.from_user.username
        )
    tests = [t for t in await db.list_tests(only_active=True) if t["question_count"] > 0]
    if not tests:
        await message.answer("Hozircha faol mavzular mavjud emas.")
        return
    total_q = sum(int(t["question_count"]) for t in tests)
    await message.answer(
        "📚 <b>Mavzular va aralash test:</b>\n"
        "Istalgan mavzuni tanlang yoki barcha mavzulardan <b>🎲 Aralash test</b> ishlang:",
        reply_markup=tests_list_kb(tests, is_admin_list=False, total_active_questions=total_q),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "stu_back_tests")
async def back_to_tests(callback: CallbackQuery, db: Database) -> None:
    tests = [t for t in await db.list_tests(only_active=True) if t["question_count"] > 0]
    if not tests:
        await callback.message.edit_text("Hozircha faol mavzular mavjud emas.")
    else:
        total_q = sum(int(t["question_count"]) for t in tests)
        await callback.message.edit_text(
            "📚 <b>Mavzular va aralash test:</b>\n"
            "Istalgan mavzuni tanlang yoki barcha mavzulardan <b>🎲 Aralash test</b> ishlang:",
            reply_markup=tests_list_kb(tests, is_admin_list=False, total_active_questions=total_q),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "stu_random_test")
async def ask_random_question_count(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    if await state.get_state() == TestSession.in_progress:
        await callback.answer("Sizda tugallanmagan test mavjud!", show_alert=True)
        return
    total_q = await db.count_active_questions()
    if total_q <= 0:
        await callback.answer("Hozircha faol savollar mavjud emas.", show_alert=True)
        return
    await state.set_state(RandomTestSetup.waiting_count)
    await callback.message.answer(
        f"🎲 <b>Aralash test rejimi</b>\n"
        f"Barcha faol mavzularda jami <b>{total_q} ta</b> savol mavjud.\n\n"
        f"Nechta savol ishlamoqchisiz? (1 dan {total_q} gacha son yozing, masalan: <b>20</b>)",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(RandomTestSetup.waiting_count, F.text == "❌ Bekor qilish")
async def cancel_random_setup(message: Message, state: FSMContext, config: Config) -> None:
    await state.clear()
    is_admin = bool(message.from_user and message.from_user.id in config.admin_ids)
    await message.answer("Bekor qilindi.", reply_markup=main_menu_kb(is_admin=is_admin))


@router.message(RandomTestSetup.waiting_count)
async def start_random_test(
    message: Message, db: Database, state: FSMContext, config: Config
) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) <= 0:
        await message.answer("Iltimos, 1 dan katta musbat son kiriting (masalan: 20):")
        return

    count = int(raw)
    total_q = await db.count_active_questions()
    if total_q <= 0:
        await state.clear()
        is_admin = bool(message.from_user and message.from_user.id in config.admin_ids)
        await message.answer(
            "Hozircha faol savollar qolmagan.",
            reply_markup=main_menu_kb(is_admin=is_admin),
        )
        return

    if count > total_q:
        await message.answer(
            f"Jami faol savollar soni <b>{total_q} ta</b>. Iltimos, {total_q} yoki undan kichik son kiriting:",
            parse_mode="HTML",
        )
        return

    user = message.from_user
    if not user:
        return
    await db.upsert_user(user.id, user.full_name, user.username)

    raw_questions = await db.get_random_active_questions(count)
    prepared_questions = [_build_question_payload(q, shuffle_options=True) for q in raw_questions]
    attempt_id = await db.create_attempt(
        user_id=user.id, test_id=None, total_questions=len(prepared_questions)
    )

    q_time = 60
    await state.set_state(TestSession.in_progress)
    await state.set_data(
        {
            "attempt_id": attempt_id,
            "test_id": None,
            "test_title": f"🎲 Aralash test ({len(prepared_questions)} savol)",
            "questions": prepared_questions,
            "current_index": 0,
            "score": 0,
            "review_items": [],
            "started_ts": time.time(),
            "question_time_seconds": q_time,
        }
    )

    is_admin = user.id in config.admin_ids
    await message.answer(
        f"🎲 Aralash test boshlandi! ({len(prepared_questions)} ta savol, har biri uchun 1 daqiqa)",
        reply_markup=main_menu_kb(is_admin=is_admin),
    )

    first_q = prepared_questions[0]
    text = _render_question_text(first_q, 0, len(prepared_questions), q_time)
    sent = await message.answer(
        text,
        reply_markup=question_options_kb(attempt_id, 0),
        parse_mode="HTML",
    )
    _schedule_question_timer(
        bot=message.bot,
        chat_id=sent.chat.id,
        message_id=sent.message_id,
        db=db,
        state=state,
        attempt_id=attempt_id,
        q_index=0,
        delay_seconds=q_time,
    )


@router.callback_query(F.data.startswith("stu_test:"))
async def preview_test(callback: CallbackQuery, db: Database) -> None:
    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    if not test or not test["is_active"] or test["question_count"] == 0:
        await callback.answer("Bu test hozircha faol emas.", show_alert=True)
        return

    q_sec = int(test.get("question_time_seconds", 60))
    if q_sec > 0:
        time_txt = f"{q_sec // 60} daqiqa" if q_sec % 60 == 0 else f"{q_sec} soniya"
        time_label = f"⏱ Har bir savol uchun: <b>{time_txt}</b>"
    else:
        time_label = "⏱ Vaqt chegarasi: <b>Cheklanmagan</b>"

    shuffle_txt = "Ha" if test["shuffle_questions"] else "Yo'q"
    await callback.message.edit_text(
        f"📘 <b>{html.escape(test['title'])}</b>\n\n"
        f"❓ Savollar soni: <b>{test['question_count']} ta</b>\n"
        f"{time_label}\n"
        f"🔀 Aralashtirish: <b>{shuffle_txt}</b>\n\n"
        "Tayyor bo'lsangiz, testni boshlang!",
        reply_markup=student_test_start_kb(test_id),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("start_test:"))
async def start_test(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    user = callback.from_user
    await db.upsert_user(user.id, user.full_name, user.username)

    current_state = await state.get_state()
    if current_state == TestSession.in_progress:
        await callback.answer("Sizda tugallanmagan test mavjud!", show_alert=True)
        return

    test_id = int(callback.data.split(":")[1])
    test = await db.get_test(test_id)
    if not test or not test["is_active"]:
        await callback.answer("Test topilmadi yoki faol emas.", show_alert=True)
        return

    raw_questions = await db.get_questions(test_id)
    if not raw_questions:
        await callback.answer("Bu testda hali savollar yo'q.", show_alert=True)
        return

    if test["shuffle_questions"]:
        random.shuffle(raw_questions)

    shuffle_opts = bool(test["shuffle_options"])
    prepared_questions = [_build_question_payload(q, shuffle_opts) for q in raw_questions]

    attempt_id = await db.create_attempt(
        user_id=user.id, test_id=test_id, total_questions=len(prepared_questions)
    )

    started_ts = time.time()
    q_time = int(test.get("question_time_seconds", 60))

    await state.set_state(TestSession.in_progress)
    await state.set_data(
        {
            "attempt_id": attempt_id,
            "test_id": test_id,
            "test_title": test["title"],
            "questions": prepared_questions,
            "current_index": 0,
            "score": 0,
            "review_items": [],
            "started_ts": started_ts,
            "question_time_seconds": q_time,
        }
    )

    first_q = prepared_questions[0]
    text = _render_question_text(first_q, 0, len(prepared_questions), q_time)
    await callback.message.edit_text(
        text,
        reply_markup=question_options_kb(attempt_id, 0),
        parse_mode="HTML",
    )
    _schedule_question_timer(
        bot=callback.bot,
        chat_id=callback.message.chat.id,
        message_id=callback.message.message_id,
        db=db,
        state=state,
        attempt_id=attempt_id,
        q_index=0,
        delay_seconds=q_time,
    )
    await callback.answer()


@router.callback_query(F.data == "noop")
async def noop_callback(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(TestSession.in_progress, F.data.startswith("ans:"))
async def answer_question(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    parts = callback.data.split(":")
    attempt_id = int(parts[1])
    q_index = int(parts[2])
    selected = parts[3]

    async with _get_attempt_lock(attempt_id):
        if await state.get_state() != TestSession.in_progress:
            await callback.answer("Test allaqachon yakunlangan.", show_alert=False)
            return
        data = await state.get_data()
        if (
            data.get("attempt_id") != attempt_id
            or data.get("current_index") != q_index
            or data.get("transitioning")
        ):
            await callback.answer("Bu savolning vaqti tugagan yoki o'tib ketgan.", show_alert=False)
            return

        _cancel_timer(attempt_id)
        await state.update_data(transitioning=True)
        current_q = data["questions"][q_index]
        is_correct = selected == current_q["correct_option"]

    await callback.answer("🟢 To'g'ri!" if is_correct else "🔴 Noto'g'ri!")
    try:
        await callback.message.edit_reply_markup(
            reply_markup=question_feedback_kb(selected, is_correct)
        )
    except TelegramBadRequest:
        pass
    await asyncio.sleep(0.35)

    chunks: list[str] = []
    async with _get_attempt_lock(attempt_id):
        if await state.get_state() != TestSession.in_progress:
            return
        await state.update_data(transitioning=False)
        finished, text, chunks = await _record_and_advance(
            bot=callback.bot,
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            db=db,
            state=state,
            attempt_id=attempt_id,
            q_index=q_index,
            selected=selected,
        )

    markup = None if finished else question_options_kb(attempt_id, q_index + 1)
    await callback.message.edit_text(
        text,
        reply_markup=markup,
        parse_mode="HTML",
    )
    if chunks:
        await _send_review_chunks(callback.bot, callback.message.chat.id, chunks)


@router.callback_query(TestSession.in_progress, F.data.startswith("finish_early:"))
async def finish_early(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    attempt_id = int(callback.data.split(":")[1])
    async with _get_attempt_lock(attempt_id):
        data = await state.get_data()
        if data.get("attempt_id") != attempt_id:
            await callback.answer("Faol test topilmadi.", show_alert=True)
            return

        summary, chunks = await _finalize_attempt(db, state, attempt_id, status="completed")
    await callback.message.edit_text(summary, parse_mode="HTML")
    if chunks:
        await _send_review_chunks(callback.bot, callback.message.chat.id, chunks)
    await callback.answer("Test yakunlandi.")


@router.message(F.text == "📊 Mening natijalarim")
async def show_my_results(message: Message, db: Database) -> None:
    user = message.from_user
    if not user:
        return
    attempts = await db.get_user_attempts(user.id, limit=10)
    if not attempts:
        await message.answer("Siz hali birorta test topshirmagansiz.")
        return

    lines = ["📊 <b>Oxirgi natijalaringiz:</b>", ""]
    for idx, a in enumerate(attempts, start=1):
        total = a["total_questions"] or 0
        score = a["score"] or 0
        pct = round((score / total) * 100, 1) if total > 0 else 0.0
        dur = _format_mm_ss(a["duration_seconds"])
        lines.append(
            f"{idx}. <b>{html.escape(a['test_title'])}</b>\n"
            f"   Natija: <b>{score}/{total}</b> ({pct}%) | ⏱ {dur}"
        )

    await message.answer("\n".join(lines), parse_mode="HTML")
