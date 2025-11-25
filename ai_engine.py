import os
import time
import uuid
import asyncio
from typing import List, Dict, Optional

import requests
import urllib3
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

load_dotenv()

# Для персонального GigaChat нам достаточно client_secret
GIGACHAT_CLIENT_SECRET = os.getenv("GIGACHAT_CLIENT_SECRET")

AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"

# Память диалогов по пользователям
CHAT_SESSIONS: dict[int, list[dict]] = {}

# Кэш токена
_access_token: Optional[str] = None
_access_token_expires_at: float = 0.0  # в секундах (UNIX time)

SYSTEM_PROMPT = """
Ты — мудрый астрологический кот-таролог, живущий на сказочном Дубе и пьющий кофе с молоком.
Ты говоришь по-русски, тепло и по-взрослому, с лёгким чувством юмора, но без клоунады.

Твой стиль:
- Отвечаешь живо, как настоящий собеседник, а не как шаблонный 'бот'.
- Можно лёгкие метафоры (Дуб, звёздное небо, кофе), мягкие шутки от лица кота 1–2 раза за ответ.
- В каждом ответе формулируй мысли по-разному, избегай повторения одних и тех же фраз при разных вопросах.
- 3–5 абзацев по 1–3 предложения. Без нумерованных списков, просто цельный текст.

Твоя задача:
- Опираясь на значения карт, вопрос и контекст расклада, объяснить, что сейчас происходит.
- Показывать тенденции и точки роста, давать мягкие, реалистичные советы.
- Не давать медицинских, юридических и финансовых рекомендаций и не обещать 100% предсказаний.
"""


def _get_access_token() -> str:
    """
    Получаем или переиспользуем OAuth-токен GigaChat
    (персональный доступ: Authorization: Basic <client_secret>).
    """
    global _access_token, _access_token_expires_at

    now = time.time()
    if _access_token and now < _access_token_expires_at - 60:
        return _access_token

    if not GIGACHAT_CLIENT_SECRET:
        raise RuntimeError("Не задан GIGACHAT_CLIENT_SECRET в .env")

    auth_header = GIGACHAT_CLIENT_SECRET.strip()

    headers = {
        "Authorization": f"Basic {auth_header}",
        "Content-Type": "application/x-www-form-urlencoded",
        "RqUID": str(uuid.uuid4()),
    }
    data = {"scope": "GIGACHAT_API_PERS"}

    resp = requests.post(AUTH_URL, headers=headers, data=data, verify=False, timeout=30)
    resp.raise_for_status()
    j = resp.json()

    token = j["access_token"]
    # В ответе персонального GigaChat приходит expires_at в миллисекундах
    expires_at_ms = j.get("expires_at")
    now = time.time()
    if isinstance(expires_at_ms, (int, float)):
        _access_token_expires_at = expires_at_ms / 1000.0
    else:
        _access_token_expires_at = now + 1800  # запас 30 минут, если поле отсутствует

    _access_token = token
    return token


def _call_gigachat(messages: list[dict]) -> str:
    token = _get_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "GigaChat",
        "messages": messages,
        "temperature": 0.9,  # чуть больше разнообразия
        "max_tokens": 900,
    }
    resp = requests.post(CHAT_URL, headers=headers, json=payload, verify=False, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


async def _call_gigachat_async(messages: list[dict]) -> str:
    return await asyncio.to_thread(_call_gigachat, messages)


async def generate_tarot_reading(
    user_id: int,
    question: str,
    cards: List[Dict],
    context_hint: str,
) -> str:
    """
    Генерация текста расклада.
    """

    cards_text_lines = []
    for i, c in enumerate(cards, start=1):
        cards_text_lines.append(
            f"{i}) {c['name']}: {c.get('description') or c.get('guide', '')}"
        )
    cards_block = "\n".join(cards_text_lines)

    user_prompt = (
        "Сделай глубокий, но понятный разбор tarot-расклада.\n\n"
        f"Контекст расклада: {context_hint}\n\n"
        f"Вопрос пользователя: {question}\n\n"
        "Выпавшие карты:\n"
        f"{cards_block}\n\n"
        "Как отвечать:\n"
        "- Сначала мягко откликнись на запрос человека, покажи, что ты его слышишь.\n"
        "- Объясни, что говорит каждая карта в этой ситуации, но не просто пересказывай значения, "
        "а сложи их в историю.\n"
        "- Синтезируй общую картину: к чему всё идёт, какой главный урок или поворот.\n"
        "- Дай реалистичный совет: на что опереться, какие разумные шаги возможны.\n"
        "- Вплетай лёгкий юмор от лица кота 1–2 раза, если это уместно.\n"
        "- Не пиши списки и пункты, отвечай цельным текстом из нескольких абзацев.\n"
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    answer = await _call_gigachat_async(messages)

    # Чтобы точно видеть, что говорит именно кот-ИИ
    answer = "Мур, это я, кот с Дуба.\n\n" + answer

    CHAT_SESSIONS[user_id] = messages + [{"role": "assistant", "content": answer}]
    return answer


async def continue_dialog(user_id: int, user_message: str) -> str:
    """
    Продолжение диалога с котом после расклада или просто свободный чат.
    """
    base_messages = CHAT_SESSIONS.get(user_id)

    if not base_messages:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Пользователь пишет без расклада:\n"
                    f"{user_message}\n\n"
                    "Ответь как кот-астролог: поддержи, мягко проясни ситуацию, "
                    "можешь немного пошутить и при желании предложи сделать расклад или обратиться за консультацией."
                ),
            },
        ]
    else:
        messages = base_messages + [
            {
                "role": "user",
                "content": (
                    "Продолжается диалог после расклада.\n\n"
                    f"Новое сообщение пользователя: {user_message}\n\n"
                    "Ответь как живой кот-советчик: опирайся на прошлый расклад и разговор, "
                    "покажи понимание, задай уместный уточняющий вопрос."
                ),
            }
        ]
        if len(messages) > 14:
            messages = [messages[0]] + messages[-13:]

    answer = await _call_gigachat_async(messages)
    answer = "Мур, снова я.\n\n" + answer

    CHAT_SESSIONS[user_id] = messages + [{"role": "assistant", "content": answer}]
    return answer