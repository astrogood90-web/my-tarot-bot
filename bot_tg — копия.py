import asyncio
import json
import os
from random import sample

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,           # ВАЖНО: добавили FSInputFile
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

IMAGES_DIR = "Images"  # на Windows регистр не важен, но пусть будет как в коде

bot = Bot(TELEGRAM_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- загрузка карт ---
with open("data/cards.json", "r", encoding="utf-8") as f:
    CARDS = json.load(f)


def get_random_cards(n: int):
    return sample(CARDS, n)


# --- типы раскладов ---
SPREAD_TYPES = {
    "quick": {
        "title": "Быстрый ответ (1 карта)",
        "cards_count": 1,
        "hint": "Краткий расклад на одну карту: общий вектор ситуации и один ясный совет.",
    },
    "love": {
        "title": "Отношения и чувства (3 карты)",
        "cards_count": 3,
        "hint": "Расклад на отношения: чувства, динамика связи, что помогает сближению.",
    },
    "path": {
        "title": "Путь души (3 карты)",
        "cards_count": 3,
        "hint": "Расклад о пути души: чему сейчас учит ситуация и где точка роста.",
    },
}


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Сделать расклад", callback_data="menu:spreads"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Инструкция по картам", callback_data="menu:guide"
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
                    text="Записаться на консультацию", callback_data="book"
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
    welcome_path = os.path.join(IMAGES_DIR, "cat_welcome.jpg")
    caption = (
        "Мур! Я кот-астролог с волшебного Дуба, с чашкой кофе с молоком в лапах.\n\n"
        "Я могу:\n"
        "• сделать для тебя расклад на Старших Арканах,\n"
        "• показать значения карт из инструкции к колоде,\n"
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

    thinking_path = os.path.join(IMAGES_DIR, "cat_thinking.jpg")
    if os.path.exists(thinking_path):
        photo = FSInputFile(thinking_path)
        await bot.send_photo(
            message.chat.id,
            photo,
            caption="Секунду, я взбираюсь повыше на Дуб и смотрю на твои карты…",
        )
    else:
        await message.answer("Секунду, я смотрю на твои карты…")

    cards = get_random_cards(cfg["cards_count"])

    for card in cards:
        img_path = os.path.join(IMAGES_DIR, card["file"])
        if os.path.exists(img_path):
            photo = FSInputFile(img_path)
            await bot.send_photo(
                message.chat.id,
                photo,
                caption=card["name"],
            )
        else:
            await message.answer(card["name"])

    ai_text = await generate_tarot_reading(
        user_id=message.from_user.id,
        question=question,
        cards=cards,
        context_hint=cfg["hint"],
    )
    await message.answer(ai_text, reply_markup=booking_keyboard())


# --- инструкция по картам ---
@dp.callback_query(F.data == "menu:guide")
async def menu_guide(callback: CallbackQuery, state: FSMContext):
    text = (
        "Инструкция к колоде.\n\n"
        "Напиши номер карты от 1 до 22 или её название.\n"
        "Например: «1» или «Дурак».\n"
        "Я покажу картинку и текст из инструкции."
    )
    await state.set_state(Guide.waiting_for_card)
    await callback.message.answer(text)
    await callback.answer()


@dp.message(Guide.waiting_for_card)
async def guide_show_card(message: Message, state: FSMContext):
    query = message.text.strip()
    card = None

    if query.isdigit():
        num = int(query)
        for c in CARDS:
            if c.get("id") == num:
                card = c
                break

    if card is None:
        q = query.lower()
        matches = [c for c in CARDS if q in c["name"].lower()]
        if len(matches) == 1:
            card = matches[0]
        elif len(matches) > 1:
            names = ", ".join(f"{c['id']}. {c['name']}" for c in matches[:10])
            await message.answer(
                "Я нашёл несколько подходящих карт, уточни номер:\n" + names
            )
            return

    if card is None:
        await message.answer(
            "Не нашёл такую карту.\n"
            "Попробуй ещё раз: введи номер от 1 до 22 или точнее напиши название."
        )
        return

    img_path = os.path.join(IMAGES_DIR, card["file"])
    title = f"{card.get('id', '')}. {card['name']}".strip(". ")
    short = card.get("description", "").strip()
    guide = card.get("guide", "").strip()

    text_parts = [f"<b>{title}</b>"]
    if short:
        text_parts.append(f"\nКратко: {short}")
    if guide:
        text_parts.append(f"\n\nИз инструкции:\n{guide}")
    text = "".join(text_parts) if text_parts else "Нет данных по этой карте."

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
        "Можешь ввести номер или название другой карты, или напиши /start, чтобы вернуться в меню."
    )


# --- запись на консультацию ---
@dp.callback_query(F.data == "book")
async def start_booking(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Если хочешь живую консультацию астролога, давай запишу тебя.\n\n"
        "Для начала напиши, как тебя зовут."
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
        f"Имя: {data['name']}\n"
        f"Контакт: {data['contact']}\n"
        f"Желаемое время: {data['datetime']}\n"
        f"Комментарий: {data['comment']}\n"
        f"Источник: Telegram (user_id={message.from_user.id})"
    )
    if ADMIN_CHAT_ID:
        await bot.send_message(ADMIN_CHAT_ID, text)

    await message.answer(
        "Спасибо, я передал твою заявку астрологу.\n"
        "В ближайшее время с тобой свяжутся, чтобы согласовать детали."
    )


# --- свободный диалог с котом ---
@dp.message()
async def general_chat(message: Message):
    reply = await continue_dialog(
        user_id=message.from_user.id, user_message=message.text
    )
    await message.answer(reply)


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())