from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from sysinfo import format_system_report


class BotState:
    def __init__(
        self,
        allowed_chat_id: int,
        on_armed: Callable[[], Awaitable[None]] | None = None,
        on_disarmed: Callable[[], Awaitable[None]] | None = None,
        manual_clip_seconds: float = 5.0,
        target_fps: int = 15,
    ) -> None:
        self.allowed_chat_id = allowed_chat_id
        self.armed = False
        self.on_armed = on_armed
        self.on_disarmed = on_disarmed
        self.manual_clip_seconds = manual_clip_seconds
        self.target_fps = target_fps
        self.cam: Any = None
        self.queue: Any = None
        self.manual_clip_lock = asyncio.Lock()
        self.manual_clip_collect: int = 0
        self.manual_clip_buffer: list = []
        self.manual_clip_done_event = asyncio.Event()
        self.manual_clip_ok: bool = False
        self.manual_clip_temp_cam: bool = False


def _allowed(state: BotState, update: Update) -> bool:
    chat = update.effective_chat
    if chat is None:
        return False
    if state.allowed_chat_id and chat.id != state.allowed_chat_id:
        return False
    return True


def build_application(token: str, state: BotState) -> Application:
    app = Application.builder().token(token).build()

    async def on_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        was = state.armed
        state.armed = True
        if not was and state.on_armed is not None:
            await state.on_armed()
        await update.effective_chat.send_message(
            "🔒 Alarm ARMED" if not was else "⚠️ Alarm ALREADY ARMED"
        )

    async def off_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        was = state.armed
        state.armed = False
        if was and state.on_disarmed is not None:
            await state.on_disarmed()
        await update.effective_chat.send_message(
            "🔓 Alarm DISARMED" if was else "ℹ️ Alarm ALREADY DISARMED"
        )

    async def status_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        await update.effective_chat.send_message("🔒 ARMED" if state.armed else "🔓 DISARMED")

    async def sysinfo_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        await update.effective_chat.send_message(format_system_report())

    async def clip_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        chat = update.effective_chat
        if state.cam is None or state.queue is None:
            await chat.send_message("⚠️ Clip command is not wired (internal error).")
            return
        async with state.manual_clip_lock:
            if state.manual_clip_collect > 0:
                await chat.send_message(
                    "⏳ A clip is already being recorded. Please wait."
                )
                return
            n = max(1, int(state.manual_clip_seconds * state.target_fps))
            state.manual_clip_done_event.clear()
            state.manual_clip_ok = False
            state.manual_clip_buffer.clear()
            state.manual_clip_collect = n
            if not state.armed:
                state.manual_clip_temp_cam = True
                state.cam.start()
            else:
                state.manual_clip_temp_cam = False
            await chat.send_message("🎥 Recording…")
            await state.manual_clip_done_event.wait()
            ok = state.manual_clip_ok
            state.manual_clip_done_event.clear()
        if not ok:
            await chat.send_message(
                "❌ Recording was cancelled (camera stopped)."
            )

    app.add_handler(CommandHandler("on", on_cmd))
    app.add_handler(CommandHandler("off", off_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("sysinfo", sysinfo_cmd))
    app.add_handler(CommandHandler("clip", clip_cmd))
    return app
