from __future__ import annotations

from typing import Awaitable, Callable

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes


class BotState:
    def __init__(
        self,
        allowed_chat_id: int,
        on_armed: Callable[[], Awaitable[None]] | None = None,
        on_disarmed: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.allowed_chat_id = allowed_chat_id
        self.armed = False
        self.on_armed = on_armed
        self.on_disarmed = on_disarmed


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
            "Motion detection is now ON" if not was else "Already armed"
        )

    async def off_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        was = state.armed
        state.armed = False
        if was and state.on_disarmed is not None:
            await state.on_disarmed()
        await update.effective_chat.send_message(
            "Motion detection is now OFF" if was else "Already disarmed"
        )

    async def status_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(state, update):
            return
        await update.effective_chat.send_message("Armed" if state.armed else "Disarmed")

    async def chatid_cmd(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_chat.send_message(f"chat id: {update.effective_chat.id}")

    app.add_handler(CommandHandler("on", on_cmd))
    app.add_handler(CommandHandler("off", off_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("chatid", chatid_cmd))
    return app
