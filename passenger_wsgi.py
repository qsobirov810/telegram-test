from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from typing import Any, Callable

from aiogram import Bot, Dispatcher
from aiogram.types import Update

from config import load_config
from database import Database
from handlers import admin, student
from storage import SQLiteStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

_loop = asyncio.new_event_loop()


def _start_loop(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    loop.run_forever()


_loop_thread = threading.Thread(target=_start_loop, args=(_loop,), daemon=True)
_loop_thread.start()

_config = load_config()
_db = Database(_config.db_path)
asyncio.run_coroutine_threadsafe(_db.init(), _loop).result(timeout=15)

_bot = Bot(token=_config.bot_token)
_dp = Dispatcher(storage=SQLiteStorage(_config.db_path))
_dp["config"] = _config
_dp["db"] = _db
_dp.include_router(admin.router)
_dp.include_router(student.router)


def _run_coro(coro: Any, timeout: float = 30.0) -> Any:
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout=timeout)


def _json_response(
    start_response: Callable[..., Any],
    status: str,
    payload: dict[str, Any],
) -> list[bytes]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    start_response(
        status,
        [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
        ],
    )
    return [body]


def application(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/") or "/"

    if method == "GET" and path.rstrip("/") in ("", "/health"):
        return _json_response(
            start_response,
            "200 OK",
            {"ok": True, "message": "Bot ishlayapti. Webhook ulash uchun /set_webhook ga kiring."},
        )

    if method == "GET" and path.rstrip("/") == "/set_webhook":
        host = environ.get("HTTP_HOST", "")
        if not host:
            return _json_response(
                start_response,
                "400 Bad Request",
                {"ok": False, "error": "HTTP_HOST topilmadi"},
            )
        webhook_url = f"https://{host}/webhook"
        _run_coro(_bot.set_webhook(url=webhook_url, drop_pending_updates=True))
        return _json_response(
            start_response,
            "200 OK",
            {"ok": True, "webhook_url": webhook_url},
        )

    if method == "POST" and path.rstrip("/") == "/webhook":
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw_body = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            update = Update.model_validate_json(raw_body)
            _run_coro(_dp.feed_update(_bot, update), timeout=30.0)
            return _json_response(start_response, "200 OK", {"ok": True})
        except Exception as exc:
            logging.exception("Webhook xatosi")
            return _json_response(
                start_response,
                "500 Internal Server Error",
                {"ok": False, "error": str(exc)},
            )

    return _json_response(start_response, "404 Not Found", {"ok": False, "error": "Topilmadi"})
