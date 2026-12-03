import asyncio
import os
from datetime import timedelta

from sqlalchemy import select

from app.auth import hasher
from app.core import cipher, digest, task_snapshot
from app.db import (
    Inventory,
    Organization,
    Reward,
    Session,
    Task,
    User,
    Wallet,
    engine,
    now,
)


async def seed():
    if os.getenv("DEMO_MODE") != "true":
        raise RuntimeError("Seed requires DEMO_MODE=true")
    async with Session.begin() as db:
        for index, name in enumerate(["Дирекция парков Казани", "Центр городских инициатив"]):
            organization = await db.scalar(select(Organization).where(Organization.name == name))
            if not organization:
                organization = Organization(name=name)
                db.add(organization)
                await db.flush()
            accounts = [
                (
                    "organizer" + str(index + 1),
                    "organizer",
                    "Организатор " + str(index + 1),
                )
            ]
            if index == 0:
                accounts += [
                    ("resident1", "resident", "Алия"),
                    ("resident2", "resident", "Тимур"),
                    ("moderator1", "moderator", "Модератор"),
                ]
            for login, role, display_name in accounts:
                if not await db.scalar(select(User).where(User.login == login)):
                    user = User(
                        login=login,
                        role=role,
                        display_name=display_name,
                        organization_id=organization.id if role == "organizer" else None,
                        password_hash=hasher.hash(os.environ["DEMO_PASSWORD"]),
                    )
                    db.add(user)
                    await db.flush()
                    if role == "resident":
                        db.add(Wallet(user_id=user.id))
            if index == 0 and not await db.scalar(select(Task.id).limit(1)):
                examples = [
                    (
                        "Поможем парку стать чище",
                        "ECOLOGY",
                        "REPORT",
                        25,
                        "Соберите мусор на прогулке и расскажите, какой участок парка вы привели в порядок.",
                    ),
                    (
                        "Какими будут парки Казани?",
                        "SURVEY",
                        "SURVEY",
                        5,
                        "Поделитесь мнением о городских парках. Ваши ответы помогут определить приоритеты развития.",
                    ),
                    (
                        "Доброе дело в своём районе",
                        "VOLUNTEERING",
                        "QR",
                        15,
                        "Присоединяйтесь к волонтёрам на районной встрече. Организатор подтвердит ваше участие персональным кодом.",
                    ),
                ]
                for title, category, mode, points, description in examples:
                    data = {
                        "title": title,
                        "description": description,
                        "conditions": description,
                        "category": category,
                        "verification_mode": mode,
                        "points": points,
                        "location_type": "ONLINE" if mode == "SURVEY" else "OFFLINE",
                        "address": "Парк имени Горького, Казань",
                        "start_at": (now() - timedelta(days=1)).isoformat(),
                        "deadline_at": (now() + timedelta(days=30)).isoformat(),
                        "repeat_policy": "ONCE",
                        "criteria": [
                            {
                                "id": "c1",
                                "type": "TEXT_MIN_LENGTH",
                                "min_length": 50,
                                "required": True,
                                "description": "Опишите результат минимум в 50 символах",
                            }
                        ]
                        if mode == "REPORT"
                        else [],
                        "survey_schema": {
                            "questions": [
                                {
                                    "id": f"q{i}",
                                    "title": title,
                                    "type": "SINGLE_CHOICE",
                                    "required": True,
                                    "options": [
                                        {"id": "a1", "label": a},
                                        {"id": "a2", "label": b},
                                    ],
                                }
                                for i, (title, a, b) in enumerate(
                                    [
                                        (
                                            "Часто бываете в парках?",
                                            "Каждую неделю",
                                            "Реже",
                                        ),
                                        (
                                            "Что важнее добавить?",
                                            "Места для отдыха",
                                            "Спортивные площадки",
                                        ),
                                        (
                                            "Готовы участвовать в субботнике?",
                                            "Да",
                                            "Пока не уверен",
                                        ),
                                    ]
                                )
                            ]
                        }
                        if mode == "SURVEY"
                        else None,
                    }
                    task = Task(
                        organization_id=organization.id,
                        status="PUBLISHED",
                        data=data,
                        published=data,
                    )
                    db.add(task)
                    await db.flush()
                    task_snapshot(db, task)
        if not await db.scalar(select(Reward.id).limit(1)):
            reward = Reward(
                title="Кофе за доброе дело",
                description="Тестовый купон на чашку кофе. Демонстрационная награда, без реального погашения.",
                provider_name="Городская кофейня · демо",
                price=25,
            )
            db.add(reward)
            await db.flush()
            for i in range(20):
                code = f"DEMO-THANKS-{i + 1:03d}"
                db.add(
                    Inventory(
                        reward_id=reward.id,
                        code_hash=digest(code),
                        code_ciphertext=cipher().encrypt(code.encode()).decode(),
                    )
                )
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
