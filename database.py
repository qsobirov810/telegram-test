from __future__ import annotations

import aiosqlite
from typing import Any


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON;")
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    username TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS tests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    time_limit_minutes INTEGER NOT NULL DEFAULT 0,
                    question_time_seconds INTEGER NOT NULL DEFAULT 60,
                    shuffle_questions INTEGER NOT NULL DEFAULT 1,
                    shuffle_options INTEGER NOT NULL DEFAULT 1,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            async with db.execute("PRAGMA table_info(tests);") as cur:
                cols = {row[1] for row in await cur.fetchall()}
            if "question_time_seconds" not in cols:
                await db.execute(
                    "ALTER TABLE tests ADD COLUMN question_time_seconds INTEGER NOT NULL DEFAULT 60;"
                )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_id INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    option_a TEXT NOT NULL,
                    option_b TEXT NOT NULL,
                    option_c TEXT NOT NULL,
                    option_d TEXT NOT NULL,
                    correct_option TEXT NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
                    explanation TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (test_id) REFERENCES tests(id) ON DELETE CASCADE
                );
                """
            )
            async with db.execute("PRAGMA table_info(questions);") as cur:
                q_cols = {row[1] for row in await cur.fetchall()}
            if "explanation" not in q_cols:
                await db.execute(
                    "ALTER TABLE questions ADD COLUMN explanation TEXT NOT NULL DEFAULT '';"
                )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    test_id INTEGER,
                    score INTEGER NOT NULL DEFAULT 0,
                    total_questions INTEGER NOT NULL DEFAULT 0,
                    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    finished_at TIMESTAMP,
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                    FOREIGN KEY (test_id) REFERENCES tests(id) ON DELETE CASCADE
                );
                """
            )
            async with db.execute("PRAGMA table_info(attempts);") as cur:
                attempt_cols = {row[1]: row for row in await cur.fetchall()}
            if "test_id" in attempt_cols and attempt_cols["test_id"][3] == 1:
                await db.execute("PRAGMA foreign_keys = OFF;")
                await db.execute(
                    """
                    CREATE TABLE attempts_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        test_id INTEGER,
                        score INTEGER NOT NULL DEFAULT 0,
                        total_questions INTEGER NOT NULL DEFAULT 0,
                        started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        finished_at TIMESTAMP,
                        duration_seconds INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'in_progress',
                        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                        FOREIGN KEY (test_id) REFERENCES tests(id) ON DELETE CASCADE
                    );
                    """
                )
                await db.execute(
                    """
                    INSERT INTO attempts_new (id, user_id, test_id, score, total_questions, started_at, finished_at, duration_seconds, status)
                    SELECT id, user_id, test_id, score, total_questions, started_at, finished_at, duration_seconds, status FROM attempts;
                    """
                )
                await db.execute("DROP TABLE attempts;")
                await db.execute("ALTER TABLE attempts_new RENAME TO attempts;")
                await db.execute("PRAGMA foreign_keys = ON;")
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS attempt_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    attempt_id INTEGER NOT NULL,
                    question_id INTEGER NOT NULL,
                    selected_option TEXT,
                    is_correct INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (attempt_id) REFERENCES attempts(id) ON DELETE CASCADE,
                    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
                );
                """
            )
            await db.commit()

    async def upsert_user(self, user_id: int, full_name: str, username: str | None) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO users (user_id, full_name, username)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    full_name = excluded.full_name,
                    username = excluded.username,
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (user_id, full_name, username),
            )
            await db.commit()

    async def create_test(
        self,
        title: str,
        time_limit_minutes: int = 0,
        shuffle_questions: bool = True,
        shuffle_options: bool = True,
        question_time_seconds: int = 60,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO tests (title, time_limit_minutes, question_time_seconds, shuffle_questions, shuffle_options)
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    title,
                    time_limit_minutes,
                    question_time_seconds,
                    int(shuffle_questions),
                    int(shuffle_options),
                ),
            )
            await db.commit()
            return cursor.lastrowid

    async def list_tests(self, only_active: bool = False) -> list[dict[str, Any]]:
        query = """
            SELECT t.id, t.title, t.time_limit_minutes, t.question_time_seconds,
                   t.shuffle_questions, t.shuffle_options, t.is_active,
                   COUNT(q.id) AS question_count
            FROM tests t
            LEFT JOIN questions q ON q.test_id = t.id
        """
        if only_active:
            query += " WHERE t.is_active = 1 "
        query += " GROUP BY t.id ORDER BY t.id DESC;"

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_test(self, test_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT t.*, COUNT(q.id) AS question_count
                FROM tests t
                LEFT JOIN questions q ON q.test_id = t.id
                WHERE t.id = ?
                GROUP BY t.id;
                """,
                (test_id,),
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def toggle_test_active(self, test_id: int) -> bool | None:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT is_active FROM tests WHERE id = ?;", (test_id,)) as cur:
                row = await cur.fetchone()
                if not row:
                    return None
                new_val = 0 if row[0] else 1
            await db.execute("UPDATE tests SET is_active = ? WHERE id = ?;", (new_val, test_id))
            await db.commit()
            return bool(new_val)

    async def delete_test(self, test_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON;")
            await db.execute("DELETE FROM tests WHERE id = ?;", (test_id,))
            await db.commit()

    async def add_question(
        self,
        test_id: int,
        question_text: str,
        option_a: str,
        option_b: str,
        option_c: str,
        option_d: str,
        correct_option: str,
        explanation: str = "",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO questions (test_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (test_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation),
            )
            await db.commit()
            return cursor.lastrowid

    async def add_questions_bulk(self, test_id: int, questions: list[dict[str, str]]) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            await db.executemany(
                """
                INSERT INTO questions (test_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        test_id,
                        q["question_text"],
                        q["option_a"],
                        q["option_b"],
                        q["option_c"],
                        q["option_d"],
                        q["correct_option"],
                        q.get("explanation", ""),
                    )
                    for q in questions
                ],
            )
            await db.commit()
            return len(questions)

    async def get_questions(self, test_id: int) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM questions WHERE test_id = ? ORDER BY id ASC;", (test_id,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def update_test(
        self,
        test_id: int,
        title: str | None = None,
        question_time_seconds: int | None = None,
        shuffle_questions: bool | None = None,
        shuffle_options: bool | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[Any] = []
        if title is not None:
            fields.append("title = ?")
            values.append(title)
        if question_time_seconds is not None:
            fields.append("question_time_seconds = ?")
            values.append(question_time_seconds)
        if shuffle_questions is not None:
            fields.append("shuffle_questions = ?")
            values.append(int(shuffle_questions))
        if shuffle_options is not None:
            fields.append("shuffle_options = ?")
            values.append(int(shuffle_options))
        if not fields:
            return
        values.append(test_id)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE tests SET {', '.join(fields)} WHERE id = ?;",
                tuple(values),
            )
            await db.commit()

    async def count_active_questions(self) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                """
                SELECT COUNT(q.id)
                FROM questions q
                JOIN tests t ON t.id = q.test_id
                WHERE t.is_active = 1;
                """
            ) as cur:
                row = await cur.fetchone()
                return int(row[0]) if row else 0

    async def get_random_active_questions(self, limit: int) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT q.*, t.title AS topic_title
                FROM questions q
                JOIN tests t ON t.id = q.test_id
                WHERE t.is_active = 1
                ORDER BY RANDOM()
                LIMIT ?;
                """,
                (limit,),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def create_attempt(self, user_id: int, test_id: int | None, total_questions: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO attempts (user_id, test_id, total_questions, status)
                VALUES (?, ?, ?, 'in_progress');
                """,
                (user_id, test_id, total_questions),
            )
            await db.commit()
            return cursor.lastrowid

    async def save_attempt_answer(
        self, attempt_id: int, question_id: int, selected_option: str | None, is_correct: bool
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO attempt_answers (attempt_id, question_id, selected_option, is_correct)
                VALUES (?, ?, ?, ?);
                """,
                (attempt_id, question_id, selected_option, int(is_correct)),
            )
            await db.commit()

    async def finish_attempt(
        self, attempt_id: int, score: int, duration_seconds: int, status: str = "completed"
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE attempts
                SET score = ?,
                    duration_seconds = ?,
                    status = ?,
                    finished_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status = 'in_progress';
                """,
                (score, duration_seconds, status, attempt_id),
            )
            await db.commit()

    async def get_attempt(self, attempt_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM attempts WHERE id = ?;", (attempt_id,)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def get_user_attempts(self, user_id: int, limit: int = 15) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT a.*, COALESCE(t.title, '🎲 Aralash test') AS test_title
                FROM attempts a
                LEFT JOIN tests t ON t.id = a.test_id
                WHERE a.user_id = ? AND a.status != 'in_progress'
                ORDER BY a.id DESC
                LIMIT ?;
                """,
                (user_id, limit),
            ) as cur:
                rows = await cur.fetchall()
                return [dict(r) for r in rows]

    async def get_results_for_export(self, test_id: int | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT
                u.full_name,
                u.username,
                u.user_id,
                COALESCE(t.title, '🎲 Aralash test') AS test_title,
                a.score,
                a.total_questions,
                a.duration_seconds,
                a.status,
                COALESCE(a.finished_at, a.started_at) AS finished_at
            FROM attempts a
            JOIN users u ON u.user_id = a.user_id
            LEFT JOIN tests t ON t.id = a.test_id
            WHERE a.status != 'in_progress'
        """
        params: tuple[Any, ...] = ()
        if test_id is not None:
            query += " AND a.test_id = ? "
            params = (test_id,)
        query += " ORDER BY a.id DESC;"

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cur:
                rows = await cur.fetchall()
                return [dict(r) for r in rows]
