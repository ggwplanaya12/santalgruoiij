from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject


class ActionLockManager:
    """Управляет asyncio-блокировками по ключу (например, game_id) для защиты от гонок."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def get_lock(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock


class CallbackCooldownMiddleware(BaseMiddleware):
    """
    Защита от повторных и слишком частых нажатий на inline-кнопки:
    - блокирует параллельное выполнение одного и того же действия для одного пользователя;
    - отсекает случайные двойные клики в пределах cooldown_seconds.
    """

    def __init__(self, cooldown_seconds: float = 0.6) -> None:
        super().__init__()
        self._cooldown = cooldown_seconds
        self._in_flight: set[tuple[int, str]] = set()
        self._last_click: dict[tuple[int, str], float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, CallbackQuery) or not event.from_user:
            return await handler(event, data)

        key = (event.from_user.id, event.data or "")
        now = time.monotonic()

        if key in self._in_flight:
            await event.answer("⏳ Действие уже выполняется...", show_alert=False)
            return None

        last_ts = self._last_click.get(key)
        if last_ts is not None and (now - last_ts) < self._cooldown:
            await event.answer()
            return None

        self._in_flight.add(key)
        self._last_click[key] = now

        # Периодическая очистка устаревших записей кэша
        if len(self._last_click) > 2000:
            cutoff = now - 60.0
            self._last_click = {k: ts for k, ts in self._last_click.items() if ts >= cutoff}

        try:
            return await handler(event, data)
        finally:
            self._in_flight.discard(key)
