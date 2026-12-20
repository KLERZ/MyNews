import json
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit

from aiogram import F, Router
from aiogram.filters.command import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
import feedparser
import httpx2
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ai.article import validate_public_url
from bot.states import RSSManagementState
from bot.news_ui import score_interest
from bot.view import start_cmd_priv
from core.db.db import async_session
from core.db.models import Admins, NewsRaw, RSSFeed


adminrtr = Router()


@adminrtr.message(Command("admin"))
async def send_admin_panel(
    msg: Message,
    ses: AsyncSession,
    state: FSMContext,
):
    if msg.from_user is None or not await _is_admin(ses, msg.from_user.id):
        return
    await start_cmd_priv(msg, state)


@adminrtr.callback_query(F.data == "rss_manage")
async def show_rss_menu(callback: CallbackQuery, ses: AsyncSession):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    kb.button(text="Добавить RSS-ленту", callback_data="rss_add_start")
    kb.button(text="Показать мои RSS-ленты", callback_data="rss_list")
    kb.adjust(1)
    await callback.message.answer(
        "RSS-ленты из этого меню сохраняются в PostgreSQL и доступны после перезапуска.",
        reply_markup=kb.as_markup(),
    )
    await callback.answer()


@adminrtr.callback_query(F.data == "rss_add_start")
async def start_add_rss(callback: CallbackQuery, ses: AsyncSession, state: FSMContext):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    await state.set_state(RSSManagementState.waiting_feed)
    await callback.message.answer(
        "Пришлите одним сообщением: <code>Название | https://example.com/feed.xml</code>\n"
        "Я проверю публичный адрес и формат RSS/Atom перед сохранением."
    )
    await callback.answer()


@adminrtr.message(RSSManagementState.waiting_feed)
async def add_rss_feed(msg: Message, ses: AsyncSession, state: FSMContext):
    if msg.from_user is None or not await _is_admin(ses, msg.from_user.id):
        await state.clear()
        return
    raw = (msg.text or "").strip()
    if "|" in raw:
        name, url = (part.strip() for part in raw.split("|", 1))
    else:
        url = raw
        name = urlsplit(url).hostname or "Новая RSS-лента"
    parsed_url = urlsplit(url)
    if (
        not name
        or len(name) > 200
        or parsed_url.scheme not in {"http", "https"}
        or not parsed_url.hostname
        or len(url) > 2_000
    ):
        await msg.answer("Формат не подходит. Пришлите <code>Название | https://сайт/rss.xml</code>.")
        return

    try:
        await validate_public_url(url)
        async with httpx2.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            timeout=12,
        ) as client:
            response = await client.get(
                url,
                headers={"User-Agent": "MyNewsBot/1.0 RSS validator"},
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)
            if not feed.version and not feed.entries:
                raise ValueError("ответ не распознан как RSS или Atom")
    except Exception as error:
        await msg.answer(f"Не удалось проверить ленту: {escape(str(error)[:250])}")
        return

    feed_name = feed.feed.get("title") if feed.feed else None
    if not name or name == parsed_url.hostname:
        name = str(feed_name or parsed_url.hostname)
    ses.add(RSSFeed(name=name, url=url, added_by=msg.from_user.id))
    try:
        await ses.commit()
    except IntegrityError:
        await ses.rollback()
        await msg.answer("Такая RSS-ссылка уже добавлена.")
        await state.clear()
        return
    await state.clear()
    await msg.answer(
        f"Добавил <b>{escape(name)}</b>. Новые публикации начнут попадать в следующие циклы сбора."
    )


@adminrtr.callback_query(F.data == "rss_list")
async def list_rss_feeds(callback: CallbackQuery, ses: AsyncSession):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    feeds = list((await ses.scalars(
        select(RSSFeed).where(RSSFeed.enabled.is_(True)).order_by(RSSFeed.name)
    )).all())
    if not feeds:
        await callback.message.answer("Пользовательских RSS-лент пока нет.")
    else:
        kb = InlineKeyboardBuilder()
        for item in feeds[:15]:
            kb.button(
                text=f"Удалить: {item.name[:45]}",
                callback_data=f"rss_remove:{item.id}",
            )
        kb.adjust(1)
        listing = "\n".join(
            f"<b>{escape(item.name)}</b> — {escape(item.url)}"
            for item in feeds[:15]
        )
        if len(feeds) > 15:
            listing += f"\n…ещё {len(feeds) - 15}. Удаление доступно для первых 15 в этом списке."
        await callback.message.answer(
            f"Ваши RSS-ленты ({len(feeds)}):\n{listing}",
            reply_markup=kb.as_markup(),
            disable_web_page_preview=True,
        )
    await callback.answer()


@adminrtr.callback_query(F.data.startswith("rss_remove:"))
async def remove_rss_feed(callback: CallbackQuery, ses: AsyncSession):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    try:
        feed_id = int(callback.data.split(":", 1)[1])
    except (ValueError, AttributeError):
        await callback.answer("Некорректный ID ленты", show_alert=True)
        return
    item = await ses.get(RSSFeed, feed_id)
    if item is None:
        await callback.answer("Лента уже удалена", show_alert=True)
        return
    await ses.delete(item)
    await ses.commit()
    await callback.answer("RSS-лента удалена", show_alert=True)
    try:
        await callback.message.edit_text(f"Удалил RSS-ленту: {escape(item.name)}")
    except Exception:
        pass


@adminrtr.message(Command("exportai"))
async def export_news_for_ai(msg: Message, ses: AsyncSession):
    if msg.from_user is None or not await _is_admin(ses, msg.from_user.id):
        return
    await _send_export(msg, "md")


@adminrtr.callback_query(F.data == "exportai_menu")
async def show_export_formats(callback: CallbackQuery, ses: AsyncSession):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    kb.button(text="Markdown с готовым промптом", callback_data="exportai:md")
    kb.button(text="JSON для анализа", callback_data="exportai:json")
    kb.adjust(1)
    await callback.message.answer(
        "Выберите формат. Markdown удобно сразу скопировать в ИИ, JSON — загрузить файлом.",
        reply_markup=kb.as_markup(),
    )
    await callback.answer()


@adminrtr.callback_query(F.data.in_({"exportai:md", "exportai:json"}))
async def export_news_callback(callback: CallbackQuery, ses: AsyncSession):
    if not await _is_admin(ses, callback.from_user.id):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    await callback.answer("Собираю новости…")
    await _send_export(callback.message, callback.data.rsplit(":", 1)[1])


async def _send_export(msg: Message, output_format: str) -> None:
    async with async_session() as session:
        rows = list((await session.scalars(
            select(NewsRaw)
            .where(NewsRaw.telegram_msg_id.is_not(None))
            .order_by(NewsRaw.fetched_at.desc())
            .limit(100)
        )).all())

    rows.sort(
        key=lambda item: score_interest(f"{item.title} {item.content}"),
        reverse=True,
    )
    prompt = (
        "Проанализируй IT-новости для русскоязычной аудитории разработчиков. "
        "Выдели топ-5, объясни важность, найди тренды и предложи идеи постов. "
        "Не выдумывай факты; ссылайся на URL."
    )
    items = [
        {
            "title": item.title,
            "summary": item.summary or item.content[:700],
            "source": item.source,
            "url": item.url,
            "interest_score": score_interest(f"{item.title} {item.content}"),
        }
        for item in rows
    ]
    payload = {
        "instructions": prompt,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": items,
    }
    if output_format == "json":
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        filename = "mynews-ai-export.json"
    else:
        lines = [
            "# Промпт для анализа сводки",
            "",
            prompt,
            "",
            f"Новостей: {len(items)}. Оценка интересности: 0–100.",
            "",
        ]
        for index, item in enumerate(items, start=1):
            lines.extend([
                f"## {index}. {item['title']} (интересность {item['interest_score']}/100)",
                f"Источник: {item['source']}",
                f"Кратко: {item['summary']}",
                f"Ссылка: {item['url']}",
                "",
            ])
        data = "\n".join(lines).encode("utf-8")
        filename = "mynews-ai-export.md"

    preview = "\n".join(
        f"{i}. {item['title'][:72]} — {item['interest_score']}/100"
        for i, item in enumerate(items[:5], start=1)
    ) or "Пока нет опубликованных новостей. Сначала запустите сбор источников."
    await msg.answer_document(
        BufferedInputFile(data, filename=filename),
        caption=(
            f"Экспорт готов: {len(items)} новостей. Топ по оценке:\n{preview}\n\n"
            "Внутри есть готовый промпт и ссылки на первоисточники."
        ),
    )


async def _is_admin(session: AsyncSession, user_id: int) -> bool:
    return await session.scalar(
        select(Admins.user_id).where(Admins.user_id == user_id)
    ) is not None
