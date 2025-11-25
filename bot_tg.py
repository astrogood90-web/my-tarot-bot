import asyncio
import json
import os
import re
from random import sample

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
)
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

from ai_engine import generate_tarot_reading, continue_dialog

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))

IMAGES_DIR = "Images"  # папка с картинками

bot = Bot(TELEGRAM_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- загрузка карт ---
with open("data/cards.json", "r", encoding="utf-8") as f:
    CARDS = json.load(f)


def get_user_name(user) -> str:
    """
    Возвращает красивое имя пользователя по данным Telegram.
    Берём сначала first_name, потом username, иначе — нейтральное 'друг'.
    """
    name = getattr(user, "first_name", None)
    if name:
        return name
    username = getattr(user, "username", None)
    if username:
        return username
    return "друг"


# --- Синонимы мастей и рангов для поиска карт по классическим названиям ---

# Ключи — как написано в именах карт в cards.json: "5 Воды", "4 Огня" и т.п.
SUIT_SYNONYMS = {
    "Огня": [
        "огонь", "огня", "огн",
        "жезл", "жезла", "жезлы", "жезлов",
        "посох", "посоха", "посохи", "посохов",
        "дракон", "дракона", "драконы", "драконов",
    ],
    "Воды": [
        "вода", "воды", "вод",
        "кубок", "кубка", "кубки", "кубков",
        "чаша", "чаши", "чаш", "чашек",
        "русалка", "русалки", "русалок",
    ],
    "Воздуха": [
        "воздух", "воздуха",
        "меч", "меча", "мечи", "мечей",
        "эльф", "эльфа", "эльфы", "эльфов",
    ],
    "Земли": [
        "земля", "земли",
        "пентакль", "пентакля", "пентакли", "пентаклей",
        "монета", "монеты", "монет",
        "динарий", "динария", "динарии", "динариев",
        "гном", "гнома", "гномы", "гномов",
    ],
}

# слова для числовых рангов (очень грубо)
RANK_WORDS = {
    "туз": "Туз",
    "единиц": "Туз",
    "единица": "Туз",
    "двойк": "2",
    "двоек": "2",
    "два": "2",
    "тройк": "3",
    "три": "3",
    "четвёрк": "4",
    "четверк": "4",
    "четыре": "4",
    "пятёрк": "5",
    "пятер": "5",
    "пять": "5",
    "шестёрк": "6",
    "шестер": "6",
    "шесть": "6",
    "семёрк": "7",
    "семер": "7",
    "семь": "7",
    "восьмёрк": "8",
    "восьмер": "8",
    "восемь": "8",
    "девятк": "9",
    "девять": "9",
    "десятк": "10",
    "десять": "10",
}

# фигурные
COURT_WORDS = {
    "паж": "Дитя",
    "дитя": "Дитя",
    "ребёнок": "Дитя",
    "ребенок": "Дитя",
    "рыцарь": "Рыцарь",
    "король": "Король",
    "королева": "Королева",
    "дама": "Королева",
}


def normalize_query_to_card_name(query: str) -> str | None:
    """
    Превращает запрос вида '5 кубков', '4 жезлов', 'королева чаш'
    в каноническое имя вида '5 Воды', '4 Огня', 'Королева Воды' и т.п.
    Если не удалось распознать — возвращает None.
    """
    q = query.lower()

    # 1) масть по синонимам
    suit_result: str | None = None
    for canon_suit, words in SUIT_SYNONYMS.items():
        if any(w in q for w in words):
            suit_result = canon_suit
            break

    # 2) ранг: фигурные -> цифра -> слово
    rank_result: str | None = None

    # фигурные
    for word, rank_name in COURT_WORDS.items():
        if word in q:
            rank_result = rank_name
            break

    # цифра
    if rank_result is None:
        m = re.search(r"\b([0-9]{1,2})\b", q)
        if m:
            num = int(m.group(1))
            if num == 1:
                rank_result = "Туз"
            elif 2 <= num <= 10:
                rank_result = str(num)

    # словесный ранг
    if rank_result is None:
        for word, val in RANK_WORDS.items():
            if word in q:
                rank_result = val
                break

    if suit_result and rank_result:
        return f"{rank_result} {suit_result}"

    return None


def get_random_cards(n: int):
    return sample(CARDS, n)


# --- типы раскладов ---
SPREAD_TYPES = {
    "quick": {
        "title": "Быстрый ответ",
        "cards_count": 1,
        "hint": (
            "Быстрый расклад на одну карту: суть ситуации прямо сейчас и один конкретный совет, "
            "на что опереться и куда направить внимание."
        ),
    },
    "develop": {
        "title": "Развитие ситуации",
        "cards_count": 3,
        "hint": (
            "Расклад на развитие ситуации: 1) как обстоят дела сейчас; "
            "2) как события склонны развиваться дальше; "
            "3) к чему всё может прийти при сохранении текущего курса и какой мудрый шаг возможен."
        ),
    },
    "month": {
        "title": "Прогноз на 1 месяц",
        "cards_count": 3,
        "hint": (
            "Прогноз на ближайший месяц: 1) общий фон и главная тема месяца; "
            "2) ключевые возможности и поддержку; "
            "3) вероятный результат и главный урок этого периода."
        ),
    },
}


def main_menu_keyboard() -> InlineKeyboardMarkup:
    """
    Главное меню, которое показываем после каждого завершённого действия.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔮 Расклад на Таро", callback_data="menu:spreads"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📘 Инструкция к картам", callback_data="menu:guide"
                )
            ],
            [
                InlineKeyboardButton(
                    text="✨ Записаться на консультацию",
                    callback_data="menu:book",
                )
            ],
            [
                InlineKeyboardButton(
                    text="😺 Поболтать о жизни", callback_data="menu:talk"
                )
            ],
        ]
    )


def spreads_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton(
                text=cfg["title"], callback_data=f"spread:{code}"
            )
        ]
        for code, cfg in SPREAD_TYPES.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def booking_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Записаться на консультацию", callback_data="menu:book"
                )
            ]
        ]
    )


class Spread(StatesGroup):
    waiting_for_question = State()


class Guide(StatesGroup):
    waiting_for_card = State()


class Booking(StatesGroup):
    name = State()
    contact = State()
    datetime = State()
    comment = State()


# --- /start ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    user_name = get_user_name(message.from_user)
    welcome_path = os.path.join(IMAGES_DIR, "cat_welcome.jpg")
    caption = (
        f"Мур, {user_name}! Я Кот Ученый.\n\n"
        "Я могу:\n"
        "• сделать для тебя расклад на Таро,\n"
        "• подсказать значение любой карты по инструкции,\n"
        "• записать на личную консультацию к астрологу,\n"
        "• просто поболтать о жизни.\n\n"
        "Выбери, с чего начнём:"
    )

    if os.path.exists(welcome_path):
        photo = FSInputFile(welcome_path)
        await bot.send_photo(message.chat.id, photo, caption=caption)
    else:
        await message.answer(caption)

    await message.answer("Меню:", reply_markup=main_menu_keyboard())


# --- меню: расклады ---
@dp.callback_query(F.data == "menu:spreads")
async def menu_spreads(callback: CallbackQuery):
    await callback.message.answer(
        "Выбери тип расклада:", reply_markup=spreads_keyboard()
    )
    await callback.answer()


# --- выбор типа расклада ---
@dp.callback_query(F.data.startswith("spread:"))
async def spread_choose(callback: CallbackQuery, state: FSMContext):
    code = callback.data.split(":", 1)[1]
    cfg = SPREAD_TYPES.get(code)
    if not cfg:
        await callback.answer("Неизвестный тип расклада.", show_alert=True)
        return
    await state.update_data(spread_code=code)
    await state.set_state(Spread.waiting_for_question)
    await callback.message.answer(
        f"Расклад: {cfg['title']}.\n\n"
        "О чём ты хочешь спросить карты? Напиши свой вопрос или опиши ситуацию."
    )
    await callback.answer()


# --- вопрос и расклад ---
@dp.message(Spread.waiting_for_question)
async def handle_spread_question(message: Message, state: FSMContext):
    user_data = await state.get_data()
    spread_code = user_data.get("spread_code", "quick")
    cfg = SPREAD_TYPES[spread_code]

    question = message.text.strip()
    await state.clear()

    user_name = get_user_name(message.from_user)

    # картинка "Кот Ученый думает"
    thinking_path = os.path.join(IMAGES_DIR, "cat_thinking.jpg")
    if os.path.exists(thinking_path):
        photo = FSInputFile(thinking_path)
        await bot.send_photo(
            message.chat.id,
            photo,
            caption=f"Секунду, {user_name}, Кот Ученый рассматривает твои карты…",
        )
    else:
        await message.answer(
            f"Секунду, {user_name}, Кот Ученый смотрит на твои карты…"
        )

    # выбираем карты
    cards = get_random_cards(cfg["cards_count"])

    # показываем каждую карту с кратким значением
    for card in cards:
        img_path = os.path.join(IMAGES_DIR, card["file"])
        caption = card["name"]
        desc = card.get("description", "").strip()
        if desc:
            caption += f"\n\n{desc}"
        if os.path.exists(img_path):
            photo = FSInputFile(img_path)
            await bot.send_photo(
                message.chat.id,
                photo,
                caption=caption,
            )
        else:
            await message.answer(caption)

    # ИИ-разбор расклада
    ai_text = await generate_tarot_reading(
        user_id=message.from_user.id,
        question=question,
        cards=cards,
        context_hint=cfg["hint"],
    )
    await message.answer(ai_text)

    # меню после расклада
    await message.answer(
        "Если захочешь, Кот Ученый может записать тебя на личную консультацию.\n"
        "А сейчас выбери, что делать дальше:",
        reply_markup=main_menu_keyboard(),
    )


# --- меню: инструкция к картам ---
@dp.callback_query(F.data == "menu:guide")
async def menu_guide(callback: CallbackQuery, state: FSMContext):
    text = (
        "Инструкция к колоде.\n\n"
        "Напиши название карты (можно в классическом виде):\n"
        "например, «5 кубков», «4 жезлов», «Королева пентаклей»,\n"
        "или точное название из колоды, вроде «3 Воды — Душевная Вечеринка»."
    )
    await state.set_state(Guide.waiting_for_card)
    await callback.message.answer(text)
    await callback.answer()


@dp.message(Guide.waiting_for_card)
async def guide_show_card(message: Message, state: FSMContext):
    query = message.text.strip()
    card = None

    # 1) если ввели просто номер id карты (1–78)
    if query.isdigit():
        num = int(query)
        for c in CARDS:
            if c.get("id") == num:
                card = c
                break

    # 2) пробуем распознать классический запрос: 5 кубков, 4 жезлов, королева чаш, паж мечей...
    if card is None:
        normalized = normalize_query_to_card_name(query)
        if normalized:
            norm_lower = normalized.lower()
            for c in CARDS:
                if c["name"].lower().startswith(norm_lower):
                    card = c
                    break

    # 3) обычный поиск по части названия
    if card is None:
        q = query.lower()
        matches = [c for c in CARDS if q in c["name"].lower()]
        if len(matches) == 1:
            card = matches[0]
        elif len(matches) > 1:
            names = "\n".join(f"• {c['name']}" for c in matches[:10])
            await message.answer(
                "Кот Ученый нашёл несколько карт с похожими названиями.\n"
                "Пожалуйста, напиши полное название одной из них:\n\n" + names
            )
            return

    if card is None:
        await message.answer(
            "Кот Ученый не нашёл такую карту.\n"
            "Попробуй ещё раз: напиши название карты (например, «5 кубков», «4 жезлов», "
            "«Королева пентаклей» или точное название из колоды)."
        )
        return

    img_path = os.path.join(IMAGES_DIR, card["file"])
    title = card["name"]  # без номера id
    short = card.get("description", "").strip()
    guide = card.get("guide", "").strip()

    text_parts = [f"<b>{title}</b>"]
    if short:
        text_parts.append(f"\nКратко: {short}")
    if guide:
        text_parts.append(f"\n\nИз инструкции:\n{guide}")
    text = "".join(text_parts)

    if os.path.exists(img_path):
        photo = FSInputFile(img_path)
        await bot.send_photo(
            message.chat.id,
            photo,
            caption=text,
            parse_mode="HTML",
        )
    else:
        await message.answer(text, parse_mode="HTML")

    await message.answer(
        "Можешь спросить другую карту или выбрать, что делать дальше:",
        reply_markup=main_menu_keyboard(),
    )


# --- меню: запись на консультацию ---
@dp.callback_query(F.data == "menu:book")
@dp.callback_query(F.data == "book")  # если где-то ещё вызовем booking_keyboard
async def start_booking(callback: CallbackQuery, state: FSMContext):
    user_name = get_user_name(callback.from_user)
    await callback.message.answer(
        f"{user_name}, если хочешь живую консультацию астролога, Кот Ученый может записать тебя.\n\n"
        "Для начала напиши, как тебя зовут (если хочешь другое имя для связи — укажи его)."
    )
    await state.set_state(Booking.name)
    await callback.answer()


@dp.message(Booking.name)
async def booking_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await message.answer("Как с тобой лучше связаться? (телефон, Telegram, ВК)")
    await state.set_state(Booking.contact)


@dp.message(Booking.contact)
async def booking_contact(message: Message, state: FSMContext):
    await state.update_data(contact=message.text.strip())
    await message.answer("Когда тебе примерно удобно встретиться? (дата/время)")
    await state.set_state(Booking.datetime)


@dp.message(Booking.datetime)
async def booking_datetime(message: Message, state: FSMContext):
    await state.update_data(datetime=message.text.strip())
    await message.answer(
        "И последний штрих: кратко опиши свой запрос (или напиши «нет»)."
    )
    await state.set_state(Booking.comment)


@dp.message(Booking.comment)
async def booking_comment(message: Message, state: FSMContext):
    await state.update_data(comment=message.text.strip())
    data = await state.get_data()
    await state.clear()

    text = (
        "📌 Новая заявка на консультацию\n\n"
        f"Имя (из формы): {data['name']}\n"
        f"Контакт: {data['contact']}\n"
        f"Желаемое время: {data['datetime']}\n"
        f"Комментарий: {data['comment']}\n"
        f"Источник: Telegram (user_id={message.from_user.id})"
    )
    if ADMIN_CHAT_ID:
        await bot.send_message(ADMIN_CHAT_ID, text)

    user_name = get_user_name(message.from_user)
    await message.answer(
        f"Спасибо, {user_name}, Кот Ученый передал твою заявку астрологу.\n"
        "В ближайшее время с тобой свяжутся, чтобы согласовать детали."
    )

    await message.answer(
        "Пока ждёшь отклика, можно потянуть ещё карты или почитать инструкцию:",
        reply_markup=main_menu_keyboard(),
    )


# --- меню: поболтать о жизни ---
@dp.callback_query(F.data == "menu:talk")
async def menu_talk(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user_name = get_user_name(callback.from_user)
    await callback.message.answer(
        f"Мур, {user_name}, давай просто поболтаем с Котом Ученым.\n"
        "Напиши, что сейчас у тебя на душе — я рядом и слушаю.",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer()


# --- свободный диалог с Котом Ученым ---
@dp.message()
async def general_chat(message: Message):
    reply = await continue_dialog(
        user_id=message.from_user.id, user_message=message.text
    )
    await message.answer(reply, reply_markup=main_menu_keyboard())


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())