from __future__ import annotations

import csv
import io
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def generate_sample_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Savollar"

    headers = ["Savol", "A", "B", "C", "D", "To'g'ri javob", "Izoh"]
    ws.append(headers)

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    ws.append([
        "O'zbekiston poytaxti qaysi shahar?",
        "Samarqand",
        "Toshkent",
        "Buxoro",
        "Xiva",
        "B",
        "Toshkent 1930-yildan beri O'zbekiston poytaxti hisoblanadi.",
    ])
    ws.append([
        "2 + 2 * 2 nechiga teng?",
        "6",
        "8",
        "4",
        "10",
        "A",
        "Avval ko'paytirish (2*2=4), keyin qo'shish (2+4=6) bajariladi.",
    ])

    widths = [45, 22, 22, 22, 22, 16, 45]
    for idx, w in enumerate(widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _normalize_correct_option(raw: str) -> str | None:
    val = str(raw).strip().upper()
    mapping = {
        "A": "A",
        "B": "B",
        "C": "C",
        "D": "D",
        "1": "A",
        "2": "B",
        "3": "C",
        "4": "D",
    }
    return mapping.get(val)


def parse_questions_file(file_bytes: bytes, filename: str) -> tuple[list[dict[str, str]], list[str]]:
    lower_name = filename.lower()
    rows: list[list[str]] = []

    if lower_name.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
        ws = wb.active
        for r in ws.iter_rows(values_only=True):
            rows.append(["" if v is None else str(v).strip() for v in r])
    elif lower_name.endswith(".csv"):
        text = file_bytes.decode("utf-8-sig", errors="replace")
        sample = text[:2048]
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        for r in reader:
            rows.append([v.strip() for v in r])
    else:
        return [], ["Faqat .xlsx yoki .csv fayllar qo'llab-quvvatlanadi."]

    if not rows:
        return [], ["Fayl bo'sh."]

    # Skip header if first row looks like a header
    start_idx = 0
    first_cell = rows[0][0].lower() if rows[0] else ""
    if first_cell in {"savol", "question", "savollar", "№", "no"}:
        start_idx = 1

    questions: list[dict[str, str]] = []
    errors: list[str] = []

    for row_num, row in enumerate(rows[start_idx:], start=start_idx + 1):
        if not any(row):
            continue
        if len(row) < 6:
            errors.append(f"{row_num}-qator: kamida 6 ta ustun bo'lishi kerak (Savol, A, B, C, D, To'g'ri javob).")
            continue

        q_text, opt_a, opt_b, opt_c, opt_d, raw_correct = row[:6]
        if not q_text or not opt_a or not opt_b or not opt_c or not opt_d:
            errors.append(f"{row_num}-qator: savol yoki variantlardan biri bo'sh.")
            continue

        correct = _normalize_correct_option(raw_correct)
        if not correct:
            errors.append(f"{row_num}-qator: to'g'ri javob '{raw_correct}' noto'g'ri (A, B, C, D bo'lishi kerak).")
            continue

        explanation = row[6].strip() if len(row) >= 7 and row[6] else ""
        questions.append(
            {
                "question_text": q_text,
                "option_a": opt_a,
                "option_b": opt_b,
                "option_c": opt_c,
                "option_d": opt_d,
                "correct_option": correct,
                "explanation": explanation,
            }
        )

    return questions, errors


def _format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    return f"{mins:02d}:{secs:02d}"


def export_results_excel(rows: list[dict[str, Any]], sheet_title: str = "Natijalar") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]

    headers = [
        "№",
        "Ism-familiya",
        "Username",
        "Telegram ID",
        "Test nomi",
        "To'g'ri javoblar",
        "Jami savollar",
        "Foiz (%)",
        "Sarflangan vaqt",
        "Holat",
        "Sana",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    status_map = {
        "completed": "Yakunlangan",
        "timeout": "Vaqt tugagan",
    }

    for idx, r in enumerate(rows, start=1):
        total = r["total_questions"] or 0
        score = r["score"] or 0
        percent = round((score / total) * 100, 1) if total > 0 else 0.0
        username = f"@{r['username']}" if r.get("username") else "-"
        ws.append(
            [
                idx,
                r["full_name"],
                username,
                r["user_id"],
                r["test_title"],
                score,
                total,
                percent,
                _format_duration(r["duration_seconds"]),
                status_map.get(r["status"], r["status"]),
                str(r["finished_at"]),
            ]
        )

    widths = [6, 26, 20, 15, 28, 16, 15, 12, 16, 15, 22]
    for idx, w in enumerate(widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
