import asyncio
import os
import tempfile
import unittest

from aiogram.fsm.storage.base import StorageKey

from database import Database
from handlers.student import _build_question_payload
from storage import SQLiteStorage
from utils.excel import (
    export_results_excel,
    generate_sample_template,
    parse_questions_file,
)


class CoreTests(unittest.TestCase):
    def test_excel_template_and_parse(self) -> None:
        tpl = generate_sample_template()
        self.assertGreater(len(tpl), 100)

        questions, errors = parse_questions_file(tpl, "savollar.xlsx")
        self.assertEqual(errors, [])
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["correct_option"], "B")
        self.assertEqual(questions[1]["correct_option"], "A")

    def test_csv_parse(self) -> None:
        csv_data = (
            "Savol;A;B;C;D;To'g'ri javob;Izoh\n"
            "2+2=?;3;4;5;6;B;2 ga 2 ni qo'shsa 4 bo'ladi\n"
            "3*3=?;6;9;12;15;2;\n"
        ).encode("utf-8")
        questions, errors = parse_questions_file(csv_data, "test.csv")
        self.assertEqual(errors, [])
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["correct_option"], "B")
        self.assertEqual(questions[0]["explanation"], "2 ga 2 ni qo'shsa 4 bo'ladi")
        self.assertEqual(questions[1]["correct_option"], "B")
        self.assertEqual(questions[1]["explanation"], "")

    def test_shuffle_preserves_correct_answer(self) -> None:
        raw_q = {
            "id": 1,
            "question_text": "Poytaxt?",
            "option_a": "Samarqand",
            "option_b": "Toshkent",
            "option_c": "Buxoro",
            "option_d": "Xiva",
            "correct_option": "B",
        }
        for _ in range(20):
            payload = _build_question_payload(raw_q, shuffle_options=True)
            correct_letter = payload["correct_option"]
            self.assertEqual(payload["options"][correct_letter], "Toshkent")

    def test_database_and_export(self) -> None:
        async def run_db() -> None:
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            try:
                db = Database(path)
                await db.init()
                await db.upsert_user(1001, "Akbar Aliyev", "Akbar_0703")

                test_id = await db.create_test("Matematika", time_limit_minutes=15)
                await db.add_question(test_id, "2+2?", "3", "4", "5", "6", "B")

                tests = await db.list_tests(only_active=True)
                self.assertEqual(len(tests), 1)
                self.assertEqual(tests[0]["question_count"], 1)

                attempt_id = await db.create_attempt(1001, test_id, 1)
                await db.save_attempt_answer(attempt_id, 1, "B", True)
                await db.finish_attempt(attempt_id, score=1, duration_seconds=42, status="completed")

                rows = await db.get_results_for_export(test_id=test_id)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["username"], "Akbar_0703")
                self.assertEqual(rows[0]["score"], 1)

                xlsx_out = export_results_excel(rows, sheet_title="Matematika")
                self.assertGreater(len(xlsx_out), 100)
            finally:
                if os.path.exists(path):
                    os.remove(path)

        asyncio.run(run_db())

    def test_sqlite_storage_shared_across_workers(self) -> None:
        async def run_storage() -> None:
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            try:
                worker1 = SQLiteStorage(path)
                worker2 = SQLiteStorage(path)
                key = StorageKey(bot_id=1, chat_id=100, user_id=100)

                await worker1.set_state(key, "TestSession:in_progress")
                await worker1.set_data(key, {"attempt_id": 7, "score": 3})

                self.assertEqual(await worker2.get_state(key), "TestSession:in_progress")
                self.assertEqual((await worker2.get_data(key))["attempt_id"], 7)

                await worker2.set_state(key, None)
                await worker2.set_data(key, {})
                self.assertIsNone(await worker1.get_state(key))
                self.assertEqual(await worker1.get_data(key), {})
            finally:
                for ext in ("", "-wal", "-shm"):
                    if os.path.exists(path + ext):
                        os.remove(path + ext)

        asyncio.run(run_storage())

    def test_topics_edit_and_random_mode(self) -> None:
        async def run_db() -> None:
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            try:
                db = Database(path)
                await db.init()
                await db.upsert_user(2002, "Dilnoza Karimova", "dilnoza_k")

                t1 = await db.create_test("1-mavzu", question_time_seconds=60)
                t2 = await db.create_test("2-mavzu", question_time_seconds=60)
                t3 = await db.create_test("3-mavzu (nofaol)", question_time_seconds=60)
                await db.toggle_test_active(t3)

                await db.update_test(t1, title="1-mavzu: Yangilangan", question_time_seconds=45)
                updated = await db.get_test(t1)
                self.assertEqual(updated["title"], "1-mavzu: Yangilangan")
                self.assertEqual(updated["question_time_seconds"], 45)

                await db.add_question(t1, "S1?", "A", "B", "C", "D", "A")
                await db.add_question(t2, "S2?", "A", "B", "C", "D", "B")
                await db.add_question(t2, "S3?", "A", "B", "C", "D", "C")
                await db.add_question(t3, "S4 (nofaol)?", "A", "B", "C", "D", "D")

                self.assertEqual(await db.count_active_questions(), 3)
                rand_qs = await db.get_random_active_questions(2)
                self.assertEqual(len(rand_qs), 2)
                for q in rand_qs:
                    self.assertNotEqual(q["question_text"], "S4 (nofaol)?")

                mix_attempt = await db.create_attempt(2002, None, 2)
                await db.finish_attempt(mix_attempt, score=2, duration_seconds=50, status="completed")

                my_attempts = await db.get_user_attempts(2002)
                self.assertEqual(len(my_attempts), 1)
                self.assertEqual(my_attempts[0]["test_title"], "🎲 Aralash test")

                export_rows = await db.get_results_for_export()
                self.assertEqual(len(export_rows), 1)
                self.assertEqual(export_rows[0]["test_title"], "🎲 Aralash test")
            finally:
                if os.path.exists(path):
                    os.remove(path)

        asyncio.run(run_db())

    def test_sqlite_storage_shared_across_workers(self) -> None:
        async def run_storage() -> None:
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            try:
                worker1 = SQLiteStorage(path)
                worker2 = SQLiteStorage(path)
                key = StorageKey(bot_id=1, chat_id=100, user_id=100)

                await worker1.set_state(key, "TestSession:in_progress")
                await worker1.set_data(key, {"attempt_id": 7, "score": 3})

                self.assertEqual(await worker2.get_state(key), "TestSession:in_progress")
                self.assertEqual((await worker2.get_data(key))["attempt_id"], 7)

                await worker2.set_state(key, None)
                await worker2.set_data(key, {})
                self.assertIsNone(await worker1.get_state(key))
                self.assertEqual(await worker1.get_data(key), {})
            finally:
                for ext in ("", "-wal", "-shm"):
                    if os.path.exists(path + ext):
                        os.remove(path + ext)

        asyncio.run(run_storage())


if __name__ == "__main__":
    unittest.main()
