"""Integration tests against a live API and real PostgreSQL.

Run after migrations and seed. Each test creates its own task/reward records.
"""

import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.db import Ledger, Redemption, Session, Wallet, now

BASE = os.getenv("TEST_API_URL", "http://backend:8000/api/v1")


async def client(login):
    result = httpx.AsyncClient(base_url=BASE, timeout=30)
    response = await result.post(
        "/auth/login", json={"login": login, "password": os.environ["DEMO_PASSWORD"]}
    )
    assert response.status_code == 200, response.text
    result.headers["Authorization"] = "Bearer " + response.json()["access_token"]
    return result


async def new_task(org, mod, mode="REPORT", points=25):
    data = {
        "title": "Тестовое доброе дело " + str(uuid4())[:8],
        "description": "Помогаем городу и проверяем работу платформы",
        "conditions": "Опишите выполненную работу подробно и честно",
        "category": "ECOLOGY",
        "location_type": "ONLINE",
        "points": points,
        "verification_mode": mode,
        "start_at": (now() - timedelta(hours=1)).isoformat(),
        "deadline_at": (now() + timedelta(days=1)).isoformat(),
        "criteria": [
            {
                "id": "c1",
                "type": "TEXT_MIN_LENGTH",
                "min_length": 50,
                "required": True,
                "description": "Минимум 50 символов",
            }
        ]
        if mode == "REPORT"
        else [],
        "repeat_policy": "ONCE",
        "survey_schema": {
            "questions": [
                {
                    "id": "q1",
                    "title": "Ваш выбор",
                    "type": "SINGLE_CHOICE",
                    "required": True,
                    "options": [
                        {"id": "a", "label": "Первый"},
                        {"id": "b", "label": "Второй"},
                    ],
                }
            ]
        }
        if mode == "SURVEY"
        else None,
    }
    response = await org.post("/organizer/tasks", json=data)
    assert response.status_code == 201, response.text
    task = response.json()
    response = await org.post(
        f"/organizer/tasks/{task['id']}/submit",
        json={"expected_version": task["version"]},
    )
    assert response.status_code == 200, response.text
    task = response.json()
    response = await mod.post(
        f"/moderator/tasks/{task['id']}/decision",
        json={"expected_version": task["version"], "action": "APPROVE"},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def start(user, task):
    response = await user.post(f"/tasks/{task['id']}/participations")
    assert response.status_code == 200, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_reports_survey_concurrent_approval_and_reward():
    org, mod, user, foreign = await asyncio.gather(
        client("organizer1"),
        client("moderator1"),
        client("resident1"),
        client("organizer2"),
    )
    try:
        assert (await user.get("/moderator/tasks")).status_code == 403
        assert (await org.get("/moderator/tasks")).status_code == 403
        before = (await user.get("/me/wallet")).json()["balance"]
        task = await new_task(org, mod)
        part = await start(user, task)
        assert await start(user, task) == part
        response = await user.post(
            f"/participations/{part}/reports",
            data={"text": "Короткий отчёт о деле"},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "CHANGES_REQUESTED"
        assert (await user.get("/me/wallet")).json()["balance"] == before
        key = str(uuid4())
        report = {
            "text": "Сегодня мы собрали мусор в парке и очистили дорожки. Всего было собрано три мешка."
        }
        response = await user.post(
            f"/participations/{part}/reports",
            data=report,
            headers={"Idempotency-Key": key},
        )
        assert response.status_code == 200, response.text
        replay = await user.post(
            f"/participations/{part}/reports",
            data=report,
            headers={"Idempotency-Key": key},
        )
        assert replay.json() == response.json()
        details = (await org.get(f"/organizer/reports/{part}")).json()
        assert len(details["submissions"]) == 2
        decision = {"action": "APPROVE", "expected_version": details["version"]}
        assert (
            await foreign.post(f"/organizer/reports/{part}/decision", json=decision)
        ).status_code == 404
        responses = await asyncio.gather(
            *[org.post(f"/organizer/reports/{part}/decision", json=decision) for _ in range(2)]
        )
        assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
        assert (await user.get("/me/wallet")).json()["balance"] == before + 25
        survey = await new_task(org, mod, "SURVEY", 5)
        sid = await start(user, survey)
        assert (
            await user.post(f"/participations/{sid}/survey", json={"answers": []})
        ).status_code == 422
        assert (
            await user.post(
                f"/participations/{sid}/survey",
                json={"answers": [{"question_id": "q1", "value": "unknown"}]},
            )
        ).status_code == 422
        answers = {"answers": [{"question_id": "q1", "value": "a"}]}
        for _ in range(2):
            assert (
                await user.post(f"/participations/{sid}/survey", json=answers)
            ).status_code == 200
        assert (await user.get("/me/wallet")).json()["balance"] == before + 30
        response = await mod.post(
            "/moderator/rewards",
            json={
                "title": "Тестовая награда",
                "description": "Только для проверки конкурентного обмена",
                "provider_name": "Тест",
                "price": 25,
            },
        )
        assert response.status_code == 201, response.text
        reward = response.json()["id"]
        coupon = "DEMO-" + str(uuid4())
        await mod.post(f"/moderator/rewards/{reward}/inventory", json={"codes": [coupon]})
        key = str(uuid4())
        responses = await asyncio.gather(
            *[
                user.post(
                    f"/rewards/{reward}/redeem",
                    json={"expected_price": 25},
                    headers={"Idempotency-Key": key},
                )
                for _ in range(2)
            ]
        )
        assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
        assert all(r.json()["code"] == coupon for r in responses)
        assert (await user.get("/me/wallet")).json()["balance"] == before + 5
        assert (
            await user.post(
                f"/rewards/{reward}/redeem",
                json={"expected_price": 26},
                headers={"Idempotency-Key": key},
            )
        ).status_code == 409
        assert (
            await user.post(
                f"/rewards/{reward}/redeem",
                json={"expected_price": 25},
                headers={"Idempotency-Key": str(uuid4())},
            )
        ).status_code == 409
        async with Session() as db:
            for wallet in (await db.scalars(select(Wallet))).all():
                total = await db.scalar(
                    select(func.coalesce(func.sum(Ledger.delta), 0)).where(
                        Ledger.user_id == wallet.user_id
                    )
                )
                assert total == wallet.balance
            assert (
                await db.scalar(
                    select(func.count()).select_from(Ledger).where(Ledger.source_id == part)
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(Redemption)
                    .where(Redemption.reward_id == reward)
                )
                == 1
            )
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, user, foreign]))


@pytest.mark.asyncio
async def test_qr_personal_revocable_and_one_time():
    org, mod, user, other = await asyncio.gather(
        client("organizer1"),
        client("moderator1"),
        client("resident1"),
        client("resident2"),
    )
    try:
        task = await new_task(org, mod, "QR", 7)
        part = await start(user, task)
        second = await start(other, task)
        old = (
            await org.post(f"/organizer/tasks/{task['id']}/tokens", json={"participation_id": part})
        ).json()
        token = (
            await org.post(f"/organizer/tasks/{task['id']}/tokens", json={"participation_id": part})
        ).json()
        assert (
            await user.post(f"/participations/{part}/code", json={"token": old["token"]})
        ).status_code == 409
        assert (
            await other.post(f"/participations/{second}/code", json={"token": token["token"]})
        ).status_code == 409
        before = (await user.get("/me/wallet")).json()["balance"]
        for _ in range(2):
            response = await user.post(
                f"/participations/{part}/code", json={"token": token["token"]}
            )
            assert response.status_code == 200, response.text
        assert (await user.get("/me/wallet")).json()["balance"] == before + 7
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, user, other]))
