import base64
import hashlib
import json
import os
from datetime import datetime
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db import Audit, Idempotency, Ledger, TaskVersion, Wallet, now


def fail(code, message, status=409, fields=None):
    raise HTTPException(status, {"code": code, "message": message, "field_errors": fields or {}})


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def cipher():
    key = hashlib.sha256(os.environ["CODE_SECRET"].encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def date(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError):
        fail("INVALID_FIELDS", "Укажите дату с часовым поясом", 422)


def version(obj, expected):
    if expected != obj.version:
        fail("INVALID_STATE", "Данные изменились. Обновите страницу")


def audit(db, actor, action, obj, reason=None):
    db.add(
        Audit(
            actor_id=actor.id if actor else None,
            action=action,
            object_id=obj.id,
            reason=reason,
        )
    )


def task_snapshot(db, task):
    db.add(TaskVersion(task_id=task.id, version=task.version, data=task.data, status=task.status))


def validate_task(data):
    errors = {}
    for field, lo, hi in [
        ("title", 5, 120),
        ("description", 20, 3000),
        ("conditions", 20, 3000),
    ]:
        value = data.get(field)
        if not isinstance(value, str) or not lo <= len(value.strip()) <= hi:
            errors[field] = f"От {lo} до {hi} символов"
    points = data.get("points")
    if type(points) is not int or not 1 <= points <= 1000:
        errors["points"] = "Целое число от 1 до 1000"
    if data.get("category") not in [
        "ECOLOGY",
        "SURVEY",
        "VOLUNTEERING",
        "SPORT",
        "OTHER",
    ]:
        errors["category"] = "Выберите категорию"
    if data.get("location_type") not in ["ONLINE", "OFFLINE"]:
        errors["location_type"] = "Выберите формат"
    if data.get("location_type") == "OFFLINE" and not data.get("address", "").strip():
        errors["address"] = "Укажите место"
    if errors:
        fail("INVALID_FIELDS", "Проверьте поля задания", 422, errors)
    if (
        not date(data.get("start_at")) < date(data.get("deadline_at"))
        or date(data["deadline_at"]) <= now()
    ):
        fail("INVALID_FIELDS", "Проверьте сроки задания", 422)
    mode = data.get("verification_mode")
    if mode not in ["REPORT", "SURVEY", "QR"] or data.get("repeat_policy", "ONCE") != "ONCE":
        fail("INVALID_FIELDS", "Недопустимый способ проверки", 422)
    if not isinstance(data.get("criteria", []), list) or any(
        not isinstance(c, dict) for c in data.get("criteria", [])
    ):
        fail("INVALID_FIELDS", "Некорректные критерии", 422)
    if mode == "REPORT" and not data.get("criteria"):
        fail("INVALID_FIELDS", "Добавьте критерии отчёта", 422)
    if mode != "REPORT" and data.get("criteria"):
        fail("INVALID_FIELDS", "Критерии отчёта допустимы только в режиме REPORT", 422)
    if mode == "SURVEY":
        questions = (data.get("survey_schema") or {}).get("questions", [])
        if not isinstance(questions, list) or any(not isinstance(q, dict) for q in questions):
            fail("INVALID_FIELDS", "Некорректная анкета", 422)
        if not 1 <= len(questions) <= 10 or len({q.get("id") for q in questions}) != len(questions):
            fail("INVALID_FIELDS", "Нужно от 1 до 10 вопросов с уникальными ID", 422)
        for q in questions:
            if (
                not q.get("id")
                or not q.get("title")
                or q.get("type") not in ["TEXT", "SINGLE_CHOICE", "MULTI_CHOICE"]
            ):
                fail("INVALID_FIELDS", "Некорректный вопрос", 422)
            options = q.get("options", [])
            if q["type"] != "TEXT" and (
                len(options) < 2
                or len({o.get("id") for o in options}) != len(options)
                or any(not o.get("id") or not o.get("label") for o in options)
            ):
                fail("INVALID_FIELDS", "Проверьте варианты ответа", 422)
    for criterion in data.get("criteria", []):
        if not criterion.get("id"):
            fail("INVALID_FIELDS", "Укажите ID критерия", 422)
        if criterion.get("type") not in [
            "TEXT_MIN_LENGTH",
            "ATTACHMENT_COUNT",
            "AI_VISUAL_CRITERION",
        ]:
            fail("INVALID_FIELDS", "Неизвестный критерий", 422)
        if (
            criterion["type"] == "TEXT_MIN_LENGTH"
            and not 10 <= criterion.get("min_length", 0) <= 2000
        ):
            fail("INVALID_FIELDS", "Длина отчёта должна быть от 10 до 2000", 422)
        if criterion["type"] == "AI_VISUAL_CRITERION" and not criterion.get("description"):
            fail("INVALID_FIELDS", "Опишите критерий ИИ", 422)
        if criterion["type"] == "ATTACHMENT_COUNT" and not 1 <= criterion.get("min_count", 0) <= 3:
            fail("INVALID_FIELDS", "Количество фото должно быть от 1 до 3", 422)


def available(task):
    data = task.published
    return bool(
        task.status == "PUBLISHED"
        and data
        and date(data["start_at"]) <= now() < date(data["deadline_at"])
    )


def can_submit(participation, task, mode):
    if participation.status not in ["STARTED", "CHANGES_REQUESTED"] or participation.escalated:
        fail("INVALID_STATE", "Участие уже отправлено или завершено")
    if not available(task):
        fail("DEADLINE_EXPIRED", "Задание закрыто или срок истёк")
    if participation.snapshot["verification_mode"] != mode:
        fail("INVALID_FIELDS", "Неверный способ подтверждения", 422)


async def lock(db, model, identifier):
    obj = await db.scalar(select(model).where(model.id == identifier).with_for_update())
    if not obj:
        fail("NOT_FOUND", "Объект не найден", 404)
    return obj


async def idempotent(db, user, scope, key, payload):
    try:
        UUID(key)
    except (ValueError, TypeError, AttributeError):
        fail("INVALID_FIELDS", "Нужен Idempotency-Key в формате UUID", 422)
    request_hash = digest(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    await db.execute(
        insert(Idempotency)
        .values(user_id=user.id, scope=scope, key=key, request_hash=request_hash)
        .on_conflict_do_nothing()
    )
    row = await db.scalar(
        select(Idempotency)
        .where(
            Idempotency.user_id == user.id,
            Idempotency.scope == scope,
            Idempotency.key == key,
        )
        .with_for_update()
    )
    if row.request_hash != request_hash:
        fail("DUPLICATE_REQUEST", "Этот ключ использован для другого запроса")
    return row


async def approve(db, participation, actor, source):
    wallet = await db.scalar(
        select(Wallet).where(Wallet.user_id == participation.user_id).with_for_update()
    )
    if participation.status == "APPROVED":
        credit = await db.scalar(select(Ledger).where(Ledger.source_type == 'CREDIT_TASK', Ledger.source_id == participation.id))
        if not credit or credit.delta != participation.snapshot['points']:
            fail('LEDGER_MISMATCH', 'Требуется проверка истории начислений', 503)
        return {
            "status": "APPROVED",
            "credited_points": participation.snapshot["points"],
            "balance": wallet.balance,
            "replayed": True,
        }
    if participation.status == "REJECTED":
        fail("INVALID_STATE", "Участие отклонено")
    points = participation.snapshot["points"]
    db.add(
        Ledger(
            user_id=participation.user_id,
            delta=points,
            source_type="CREDIT_TASK",
            source_id=participation.id,
            title=participation.snapshot["title"],
        )
    )
    wallet.balance += points
    participation.status = "APPROVED"
    participation.version += 1
    participation.source = source
    participation.completed_at = now()
    participation.reason = None
    audit(db, actor, "APPROVE", participation)
    return {
        "participation_id": participation.id,
        "status": "APPROVED",
        "credited_points": points,
        "balance": wallet.balance,
        "replayed": False,
    }
