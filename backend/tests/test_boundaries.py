import asyncio
import io
from datetime import timedelta
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import select
from test_flow import client, new_task, start

from app.core import available
from app.db import Job, Session, Task, Token, now
from app.worker import AIResult


def test_exact_deadline(monkeypatch):
    from app import core

    instant = now()
    monkeypatch.setattr(core, "now", lambda: instant)
    task = Task(
        status="PUBLISHED",
        published={
            "start_at": (instant - timedelta(hours=1)).isoformat(),
            "deadline_at": instant.isoformat(),
        },
    )
    assert not available(task)
    task.published = {
        **task.published,
        "deadline_at": (instant + timedelta(microseconds=1)).isoformat(),
    }
    assert available(task)


def test_ai_schema_rejects_invalid_result():
    with pytest.raises(ValueError):
        AIResult.model_validate({"recommendation": "APPROVE", "criteria_results": [], "flags": []})


@pytest.mark.asyncio
async def test_moderation_return_revision_and_invisible_draft():
    org, mod, user = await asyncio.gather(
        client("organizer1"), client("moderator1"), client("resident2")
    )
    try:
        draft = (await org.post("/organizer/tasks", json={"title": "Черновик"})).json()
        identifier = draft["id"]
        assert (await user.get("/tasks/" + identifier)).status_code == 404
        assert (
            await org.post(f"/organizer/tasks/{identifier}/submit", json={"expected_version": 1})
        ).status_code == 422
        template = await new_task(org, mod)
        response = await org.patch(
            "/organizer/tasks/" + identifier, json={**template, "expected_version": 1}
        )
        assert response.status_code == 200, response.text
        version = response.json()["version"]
        submitted = await org.post(
            f"/organizer/tasks/{identifier}/submit", json={"expected_version": version}
        )
        version = submitted.json()["version"]
        assert (
            await mod.post(
                f"/moderator/tasks/{identifier}/decision",
                json={"expected_version": version, "action": "RETURN"},
            )
        ).status_code == 422
        returned = await mod.post(
            f"/moderator/tasks/{identifier}/decision",
            json={
                "expected_version": version,
                "action": "RETURN",
                "reason": "Уточните условия",
            },
        )
        assert returned.json()["status"] == "CHANGES_REQUESTED"
        assert (await user.get("/tasks/" + identifier)).status_code == 404
        edited = await org.patch(
            "/organizer/tasks/" + identifier,
            json={
                "expected_version": returned.json()["version"],
                "title": "Уточнённое доброе дело",
            },
        )
        submitted = await org.post(
            f"/organizer/tasks/{identifier}/submit",
            json={"expected_version": edited.json()["version"]},
        )
        published = await mod.post(
            f"/moderator/tasks/{identifier}/decision",
            json={"expected_version": submitted.json()["version"], "action": "APPROVE"},
        )
        assert published.json()["status"] == "PUBLISHED"
        assert (await user.get("/tasks/" + identifier)).status_code == 200
        assert (
            await org.patch(
                "/organizer/tasks/" + identifier,
                json={"expected_version": published.json()["version"], "points": 999},
            )
        ).status_code == 409
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, user]))


@pytest.mark.asyncio
async def test_photos_scope_duplicates_escalation_and_late_ai():
    org, mod, user, other = await asyncio.gather(
        client("organizer1"),
        client("moderator1"),
        client("resident1"),
        client("resident2"),
    )
    try:
        task = await new_task(org, mod)
        part = await start(user, task)
        text = "Подробный отчёт о выполненном деле. Мы убрали территорию парка и помогли городу."
        bad = await user.post(
            f"/participations/{part}/reports",
            data={"text": text},
            files={"attachments": ("fake.jpg", b"not an image", "image/jpeg")},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert bad.status_code == 422
        image = io.BytesIO()
        Image.new("RGB", (20, 20), "green").save(image, format="PNG")
        response = await user.post(
            f"/participations/{part}/reports",
            data={"text": text},
            files={"attachments": ("demo.png", image.getvalue(), "image/png")},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 200, response.text
        detail = (await user.get("/participations/" + part)).json()
        attachment = detail["submissions"][0]["attachments"][0]
        assert (await other.get("/attachments/" + attachment)).status_code == 404
        assert (await org.get("/attachments/" + attachment)).status_code == 200
        escalated = await org.post(
            f"/organizer/reports/{part}/escalate",
            json={
                "expected_version": detail["version"],
                "reason": "Нужна дополнительная проверка",
            },
        )
        assert escalated.status_code == 200
        detail = (await mod.get("/moderator/exceptions/" + part)).json()
        assert (
            await org.post(
                f"/organizer/reports/{part}/decision",
                json={"action": "APPROVE", "expected_version": detail["version"]},
            )
        ).status_code == 409
        decision = {
            "action": "APPROVE",
            "reason": "Условия выполнены",
            "expected_version": detail["version"],
        }
        results = await asyncio.gather(
            *[mod.post(f"/moderator/exceptions/{part}/resolve", json=decision) for _ in range(2)]
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        async with Session.begin() as db:
            job = await db.scalar(
                select(Job)
                .where(Job.submission_id == detail["submissions"][0]["id"])
                .with_for_update()
            )
            job.result = {"recommendation": "NEEDS_FIX", "flags": ["Поздний ответ"]}
            job.state = "DONE"
        assert (await user.get("/participations/" + part)).json()["status"] == "APPROVED"
        second = await start(other, task)
        response = await other.post(
            f"/participations/{second}/reports",
            data={"text": text},
            files={"attachments": ("demo.png", image.getvalue(), "image/png")},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert "Точное совпадение фотографии" in response.json()["rules"]["risk_flags"]
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, user, other]))


@pytest.mark.asyncio
async def test_expired_qr_and_rejected_report_never_credit():
    org, mod, user = await asyncio.gather(
        client("organizer1"), client("moderator1"), client("resident2")
    )
    try:
        task = await new_task(org, mod, "QR")
        part = await start(user, task)
        issued = (
            await org.post(f"/organizer/tasks/{task['id']}/tokens", json={"participation_id": part})
        ).json()
        async with Session.begin() as db:
            token = await db.get(Token, issued["id"])
            token.expires_at = now() - timedelta(seconds=1)
        before = (await user.get("/me/wallet")).json()["balance"]
        assert (
            await user.post(f"/participations/{part}/code", json={"token": issued["token"]})
        ).status_code == 409
        task = await new_task(org, mod)
        part = await start(user, task)
        await user.post(
            f"/participations/{part}/reports",
            data={"text": "Подробный отчёт для проверки отклонения без начисления баллов."},
            headers={"Idempotency-Key": str(uuid4())},
        )
        detail = (await org.get("/organizer/reports/" + part)).json()
        response = await org.post(
            f"/organizer/reports/{part}/decision",
            json={
                "action": "REJECT",
                "reason": "Условия не выполнены",
                "expected_version": detail["version"],
            },
        )
        assert response.json()["status"] == "REJECTED"
        assert (await user.get("/me/wallet")).json()["balance"] == before
        assert (
            await user.post(
                f"/participations/{part}/reports",
                data={"text": "Попытка повторного отчёта после окончательного отклонения."},
                headers={"Idempotency-Key": str(uuid4())},
            )
        ).status_code == 409
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, user]))
