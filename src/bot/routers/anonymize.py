import io
import random
import string
from dataclasses import dataclass
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from utils.inline import delete_inline

anrtr = Router()


class AnonymizeState(StatesGroup):
    waiting_file = State()


@dataclass(frozen=True)
class HabrCoverResult:
    data: bytes
    width: int
    height: int
    lossless: bool


def prepare_habr_cover(data: bytes, *, max_bytes: int = 1_000_000) -> HabrCoverResult:
    """Strip metadata and encode a Habr-ready WebP image under the hard cap."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as original:
        if getattr(original, "is_animated", False):
            raise ValueError("Анимированные изображения для обложки не поддерживаются.")
        image = ImageOps.exif_transpose(original)
        image.load()
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
        else:
            image = image.copy()

    def encode(current: Image.Image, *, lossless: bool, quality: int = 100) -> bytes:
        output = io.BytesIO()
        current.save(
            output,
            format="WEBP",
            lossless=lossless,
            quality=quality,
            method=6,
            exact=True,
        )
        return output.getvalue()

    lossless_data = encode(image, lossless=True)
    if len(lossless_data) <= max_bytes:
        return HabrCoverResult(lossless_data, image.width, image.height, True)

    # Lossless cannot meet the strict size cap for many photos. Keep dimensions
    # first and seek the highest visual quality; downscale only as a last resort.
    candidate = image
    while True:
        for quality in (98, 95, 92, 88, 84, 80, 76, 72, 68, 64, 60):
            encoded = encode(candidate, lossless=False, quality=quality)
            if len(encoded) <= max_bytes:
                return HabrCoverResult(encoded, candidate.width, candidate.height, False)
        if max(candidate.size) <= 480:
            break
        candidate = candidate.resize(
            (max(1, round(candidate.width * 0.85)), max(1, round(candidate.height * 0.85))),
            Image.Resampling.LANCZOS,
        )
    raise ValueError("Не получилось сжать изображение до 1 МБ. Попробуйте другое изображение.")


def _random_filename(original: str) -> str:
    ext = original.rsplit(".", 1)[-1] if "." in original else "bin"
    name = "".join(random.choices(string.ascii_lowercase + string.digits, k=12))
    return f"{name}.{ext}"


def _strip_image_metadata(data: bytes, filename: str) -> tuple[bytes, str]:
    from PIL import Image

    img = Image.open(io.BytesIO(data))

    cleaned = img.copy()
    cleaned.info.clear()

    buf = io.BytesIO()
    fmt = img.format or "PNG"
    if fmt == "JPEG":
        cleaned.save(buf, format="JPEG", exif=b"")
    elif fmt == "PNG":
        cleaned.save(buf, format="PNG")
    elif fmt == "WEBP":
        cleaned.save(buf, format="WEBP")
    elif fmt == "GIF":
        cleaned.save(buf, format="GIF")
    elif fmt == "BMP":
        cleaned.save(buf, format="BMP")
    else:
        cleaned.save(buf, format=fmt)

    buf.seek(0)
    return buf.read(), _random_filename(filename)


def process_file(data: bytes, filename: str) -> tuple[bytes, str]:
    lower = filename.lower()
    image_exts = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tiff")
    if any(lower.endswith(e) for e in image_exts):
        try:
            return _strip_image_metadata(data, filename)
        except Exception:
            pass

    return data, _random_filename(filename)


@anrtr.callback_query(F.data == "anonymize")
async def start_anonymize(clck: CallbackQuery, state: FSMContext):
    kb = InlineKeyboardBuilder()
    kb.button(text="Отмена", callback_data="cancel_anonymize", icon_custom_emoji_id="5260748017434130156")
    kb.adjust(1)

    await state.set_state(AnonymizeState.waiting_file)
    await clck.message.edit_text(
        text=(
            "<b>Отправьте файл или фото</b>\n\n"
            "Я удалю метаданные (EXIF и т.д.) "
            "и верну файл с рандомным именем."
        ),
        reply_markup=kb.as_markup(),
    )
    await state.update_data(mode="metadata", previn=clck.message.message_id)
    await clck.answer()


@anrtr.callback_query(F.data == "habr_cover")
async def start_habr_cover(clck: CallbackQuery, state: FSMContext):
    kb = InlineKeyboardBuilder()
    kb.button(text="Отмена", callback_data="cancel_anonymize")
    await state.set_state(AnonymizeState.waiting_file)
    await state.update_data(mode="habr_cover", previn=clck.message.message_id)
    await clck.message.edit_text(
        "Пришлите обложку (фото или изображение-файл).\n\n"
        "Подготовлю WebP до 1 МБ, удалю метаданные и сохраню максимум качества.",
        reply_markup=kb.as_markup(),
    )
    await clck.answer()


@anrtr.callback_query(F.data == "cancel_anonymize")
async def cancel_anonymize(clck: CallbackQuery, state: FSMContext):
    await delete_inline(state, clck)
    await state.clear()
    await clck.message.edit_text("Отменено.")
    await clck.answer()


@anrtr.message(AnonymizeState.waiting_file, F.document)
async def handle_file(msg: Message, state: FSMContext, bot: Bot):
    doc = msg.document
    if not doc or not doc.file_name:
        await msg.answer("Не удалось определить имя файла.")
        return

    if doc.file_size and doc.file_size > 50 * 1024 * 1024:
        await msg.answer("Файл слишком большой (макс. 50 МБ).")
        return

    state_data = await state.get_data()
    await delete_inline(state, msg)
    await state.clear()

    status = await msg.answer("⏳ Обрабатываю файл...")

    file_info = await bot.get_file(doc.file_id)
    raw = await bot.download_file(file_info.file_path)
    data = raw.read()

    if state_data.get("mode") == "habr_cover":
        await _send_habr_cover(msg, data, bot, status)
        return

    result, new_name = process_file(data, doc.file_name)

    await bot.send_document(
        chat_id=msg.chat.id,
        document=BufferedInputFile(result, filename=new_name),
        caption=f"Готово: <code>{new_name}</code>",
    )
    await bot.delete_message(chat_id=status.chat.id, message_id=status.message_id)


@anrtr.message(AnonymizeState.waiting_file, F.photo)
async def handle_photo(msg: Message, state: FSMContext, bot: Bot):
    photo = msg.photo[-1]

    state_data = await state.get_data()
    await delete_inline(state, msg)
    await state.clear()

    status = await msg.answer("⏳ Обрабатываю фото...")

    file_info = await bot.get_file(photo.file_id)
    raw = await bot.download_file(file_info.file_path)
    data = raw.read()

    if state_data.get("mode") == "habr_cover":
        await _send_habr_cover(msg, data, bot, status)
        return

    result, new_name = _strip_image_metadata(data, "photo.jpg")

    await bot.send_document(
        chat_id=msg.chat.id,
        document=BufferedInputFile(result, filename=new_name),
        caption=f"Готово: <code>{new_name}</code>",
    )
    await bot.delete_message(chat_id=status.chat.id, message_id=status.message_id)


async def _send_habr_cover(msg: Message, data: bytes, bot: Bot, status: Message):
    try:
        result = prepare_habr_cover(data)
    except Exception as error:
        await bot.delete_message(chat_id=status.chat.id, message_id=status.message_id)
        await msg.answer(f"Не смог обработать изображение: {error}")
        return

    size_kb = len(result.data) / 1024
    quality_note = "без потери пикселей" if result.lossless else "с визуально высоким качеством"
    await msg.answer_document(
        BufferedInputFile(result.data, filename="habr-cover.webp"),
        caption=(
            f"Готово для Habr: WebP, {size_kb:.0f} КБ, "
            f"{result.width}×{result.height}, {quality_note}. Метаданные удалены."
        ),
    )
    await bot.delete_message(chat_id=status.chat.id, message_id=status.message_id)
