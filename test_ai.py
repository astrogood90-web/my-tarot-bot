import asyncio
from ai_engine import generate_tarot_reading

async def main():
    cards = [
        {"name": "Дурак", "description": "Начало пути, доверие жизни, шаг в неизвестность."},
        {"name": "Солнце", "description": "Ясность, радость, успех, раскрытие потенциала."},
        {"name": "Мир", "description": "Завершение цикла, целостность, переход на новый уровень."}
    ]

    text = await generate_tarot_reading(
        user_id=123,
        question="Какой сейчас главный урок в моей личной жизни?",
        cards=cards,
        context_hint="Тестовый расклад на отношения (3 карты)."
    )
    print("\n----- ОТВЕТ КОТА -----\n")
    print(text)

if __name__ == "__main__":
    asyncio.run(main())