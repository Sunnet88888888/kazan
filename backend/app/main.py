import hashlib
import io
import os
import secrets
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import imagehash
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, cast, func, select, text

from app.auth import current, database, roles, throttle
from app.auth import router as auth_router
from app.core import (
    approve,
    audit,
    available,
    can_submit,
    cipher,
    date,
    digest,
    fail,
    idempotent,
    lock,
    task_snapshot,
    validate_task,
    version,
)
from app.db import (
    Attachment,
    Audit,
    Inventory,
    Job,
    Ledger,
    Organization,
    Participation,
    Redemption,
    Reward,
    Submission,
    Task,
    TaskVersion,
    Token,
    User,
    Wallet,
    now,
)
from app.schemas import TaskDraft, WalletResponse

app = FastAPI(title="Город говорит спасибо", version="1.0.0")
app.include_router(auth_router)
P = "/api/v1"
resident = roles("resident")
organizer = roles("organizer")
moderator = roles("moderator")
storage = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))


@app.middleware("http")
async def request_context(request, call_next):
    request.state.request_id = str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    error = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {"code": "ERROR", "message": str(exc.detail), "field_errors": {}}
    )
    return JSONResponse(
        {"error": {**error, "request_id": request.state.request_id}},
        status_code=exc.status_code,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    fields = {".".join(str(x) for x in e["loc"]): e["msg"] for e in exc.errors()}
    return JSONResponse(
        {
            "error": {
                "code": "INVALID_FIELDS",
                "message": "Проверьте введённые данные",
                "field_errors": fields,
                "request_id": request.state.request_id,
            }
        },
        status_code=422,
    )


@app.get("/health/live")
async def live():
    return {"status": "ok"}


@app.get("/health/ready")
async def ready(db=Depends(database, scope="function")):
    await db.execute(text("SELECT 1"))
    return {"status": "ready"}


def own_task(task, user):
    if user.role == "organizer" and task.organization_id != user.organization_id:
        fail("NOT_FOUND", "Задание не найдено", 404)


async def own_part(db, identifier, user):
    part = await lock(db, Participation, identifier)
    task = await db.get(Task, part.task_id)
    if user.role == "resident" and part.user_id != user.id:
        fail("NOT_FOUND", "Участие не найдено", 404)
    own_task(task, user)
    return part, task


def page(items, limit=20, offset=0):
    return {
        "items": items[offset : offset + limit],
        "total": len(items),
        "limit": limit,
        "offset": offset,
    }


async def task_data(db, task, user=None):
    organization = await db.get(Organization, task.organization_id)
    data = task.published if user and user.role == "resident" else task.data
    result = {
        **(data or {}),
        "id": task.id,
        "status": task.status,
        "version": task.version,
        "reason": task.reason,
        "organization_name": organization.name,
    }
    if user and user.role == "resident":
        part = await db.scalar(
            select(Participation).where(
                Participation.task_id == task.id, Participation.user_id == user.id
            )
        )
        result["own_participation"] = {"id": part.id, "status": part.status} if part else None
    return result


class VersionBody(BaseModel):
    expected_version: int
    reason: str | None = Field(default=None, max_length=2000)


class Decision(VersionBody):
    action: str


@app.get(P + "/tasks")
async def tasks(
    q: str = "",
    category: str = "",
    mode: str = "",
    sort: str = "deadline",
    min_points: int = 0,
    max_points: int = 1000,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user=Depends(resident),
    db=Depends(database, scope="function"),
):
    published = Task.published
    filters = [
        Task.status == "PUBLISHED",
        cast(published["start_at"].astext, DateTime(timezone=True)) <= now(),
        cast(published["deadline_at"].astext, DateTime(timezone=True)) > now(),
        cast(published["points"].astext, Integer).between(min_points, max_points),
    ]
    if category:
        filters.append(published["category"].astext == category)
    if mode:
        filters.append(published["verification_mode"].astext == mode)
    if q:
        filters.append(
            (published["title"].astext + published["description"].astext).icontains(
                q, autoescape=True
            )
        )
    total = await db.scalar(select(func.count()).select_from(Task).where(*filters))
    ordering = (
        cast(published["points"].astext, Integer).desc()
        if sort == "points"
        else published["deadline_at"].astext
    )
    matches = (
        await db.execute(
            select(Task, Organization.name, Participation.id, Participation.status)
            .join(Organization, Task.organization_id == Organization.id)
            .outerjoin(
                Participation,
                (Participation.task_id == Task.id) & (Participation.user_id == user.id),
            )
            .where(*filters)
            .order_by(ordering, Task.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return {
        "items": [
            {
                **t.published,
                "id": t.id,
                "status": t.status,
                "version": t.version,
                "organization_name": organization_name,
                "own_participation": {"id": participation_id, "status": participation_status}
                if participation_id
                else None,
            }
            for t, organization_name, participation_id, participation_status in matches
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get(P + "/tasks/{identifier}")
async def task_detail(
    identifier: str, user=Depends(resident), db=Depends(database, scope="function")
):
    task = await db.get(Task, identifier)
    part = await db.scalar(
        select(Participation).where(
            Participation.task_id == identifier, Participation.user_id == user.id
        )
    )
    if not task or (not available(task) and not part):
        fail("NOT_FOUND", "Задание недоступно", 404)
    return await task_data(db, task, user)


@app.get(P + "/organizer/tasks")
@app.get(P + "/moderator/tasks")
async def staff_tasks(
    status: str = "",
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user=Depends(roles("organizer", "moderator")),
    db=Depends(database, scope="function"),
):
    stmt = select(Task).order_by(Task.created_at.desc(), Task.id)
    if user.role == "organizer":
        stmt = stmt.where(Task.organization_id == user.organization_id)
    if status:
        stmt = stmt.where(Task.status == status)
    rows = (await db.scalars(stmt)).all()
    return page([await task_data(db, t) for t in rows], limit, offset)


@app.get(P + "/organizer/tasks/{identifier}")
@app.get(P + "/moderator/tasks/{identifier}")
async def staff_task(
    identifier: str,
    user=Depends(roles("organizer", "moderator")),
    db=Depends(database, scope="function"),
):
    task = await lock(db, Task, identifier)
    own_task(task, user)
    result = await task_data(db, task)
    versions = (
        await db.scalars(
            select(TaskVersion)
            .where(TaskVersion.task_id == identifier)
            .order_by(TaskVersion.version)
        )
    ).all()
    result["history"] = [
        {"version": v.version, "status": v.status, "data": v.data} for v in versions
    ]
    return result


@app.post(P + "/organizer/tasks", status_code=201)
async def create_task(
    body: TaskDraft, user=Depends(organizer), db=Depends(database, scope="function")
):
    task = Task(
        organization_id=user.organization_id, data=body.model_dump(exclude={"expected_version"})
    )
    db.add(task)
    await db.flush()
    task_snapshot(db, task)
    audit(db, user, "CREATE_TASK", task)
    return await task_data(db, task)


@app.patch(P + "/organizer/tasks/{identifier}")
async def edit_task(
    identifier: str,
    body: TaskDraft,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    task = await lock(db, Task, identifier)
    own_task(task, user)
    version(task, body.expected_version)
    if task.status not in ["DRAFT", "CHANGES_REQUESTED"]:
        fail("INVALID_STATE", "Редактирование доступно для черновика")
    task.data = {**task.data, **body.model_dump(exclude_unset=True, exclude={"expected_version"})}
    task.status = "DRAFT"
    task.version += 1
    task_snapshot(db, task)
    return await task_data(db, task)


@app.post(P + "/organizer/tasks/{identifier}/submit")
async def submit_task(
    identifier: str,
    body: VersionBody,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    task = await lock(db, Task, identifier)
    own_task(task, user)
    version(task, body.expected_version)
    if task.status != "DRAFT":
        fail("INVALID_STATE", "Подать можно только черновик")
    validate_task(task.data)
    task.status = "PENDING_REVIEW"
    task.version += 1
    task_snapshot(db, task)
    audit(db, user, "SUBMIT_TASK", task)
    return await task_data(db, task)


@app.post(P + "/moderator/tasks/{identifier}/decision")
async def moderate_task(
    identifier: str,
    body: Decision,
    user=Depends(moderator),
    db=Depends(database, scope="function"),
):
    task = await lock(db, Task, identifier)
    version(task, body.expected_version)
    if task.status != "PENDING_REVIEW" or body.action not in ["APPROVE", "RETURN"]:
        fail("INVALID_STATE", "Заявка уже рассмотрена")
    if body.action == "RETURN" and not (body.reason or "").strip():
        fail("INVALID_FIELDS", "Укажите причину", 422)
    if body.action == "APPROVE":
        validate_task(task.data)
        task.published = dict(task.data)
    task.status = "PUBLISHED" if body.action == "APPROVE" else "CHANGES_REQUESTED"
    task.reason = body.reason
    task.version += 1
    task_snapshot(db, task)
    audit(db, user, body.action + "_TASK", task, body.reason)
    return await task_data(db, task)


@app.post(P + "/organizer/tasks/{identifier}/close")
async def close_task(
    identifier: str,
    body: VersionBody,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    task = await lock(db, Task, identifier)
    own_task(task, user)
    version(task, body.expected_version)
    if task.status != "PUBLISHED":
        fail("INVALID_STATE", "Задание уже закрыто")
    task.status = "CLOSED"
    task.version += 1
    task.reason = body.reason
    task_snapshot(db, task)
    audit(db, user, "CLOSE_TASK", task, body.reason)
    return await task_data(db, task)


@app.post(P + "/tasks/{identifier}/participations")
async def participate(
    identifier: str, user=Depends(resident), db=Depends(database, scope="function")
):
    old = await db.scalar(
        select(Participation).where(
            Participation.task_id == identifier, Participation.user_id == user.id
        )
    )
    if old:
        return {"id": old.id, "status": old.status}
    task = await lock(db, Task, identifier)
    old = await db.scalar(
        select(Participation).where(
            Participation.task_id == identifier, Participation.user_id == user.id
        )
    )
    if old:
        return {"id": old.id, "status": old.status}
    if not available(task):
        fail("NOT_PUBLISHED", "Задание недоступно")
    part = Participation(user_id=user.id, task_id=identifier, snapshot=task.published)
    db.add(part)
    await db.flush()
    return {"id": part.id, "status": part.status}


async def part_data(db, part):
    submissions = (
        await db.scalars(
            select(Submission)
            .where(Submission.participation_id == part.id)
            .order_by(Submission.attempt)
        )
    ).all()
    versions = []
    for sub in submissions:
        attachments = (
            await db.scalars(select(Attachment).where(Attachment.submission_id == sub.id))
        ).all()
        job = await db.scalar(select(Job).where(Job.submission_id == sub.id))
        versions.append(
            {
                "id": sub.id,
                "attempt": sub.attempt,
                "text": sub.text,
                "answers": sub.answers,
                "result": sub.result,
                "attachments": [a.id for a in attachments],
                "ai": job.result if job else None,
            }
        )
    user = await db.get(User, part.user_id)
    return {
        "id": part.id,
        "task_id": part.task_id,
        "user_name": user.display_name,
        "status": part.status,
        "version": part.version,
        "snapshot": part.snapshot,
        "decision_reason": part.reason,
        "escalated": part.escalated,
        "credited_points": part.snapshot["points"] if part.status == "APPROVED" else 0,
        "submissions": versions,
    }


@app.get(P + "/me/participations")
async def my_parts(
    status: str = "", user=Depends(resident), db=Depends(database, scope="function")
):
    stmt = (
        select(Participation)
        .where(Participation.user_id == user.id)
        .order_by(Participation.created_at.desc())
    )
    if status:
        stmt = stmt.where(Participation.status == status)
    return page([await part_data(db, p) for p in (await db.scalars(stmt)).all()], 100)


@app.get(P + "/participations/{identifier}")
@app.get(P + "/organizer/reports/{identifier}")
async def participation_detail(
    identifier: str, user=Depends(current), db=Depends(database, scope="function")
):
    part, _ = await own_part(db, identifier, user)
    if user.role == "moderator" and not part.escalated:
        fail("FORBIDDEN", "Отчёт не передан модератору", 403)
    return await part_data(db, part)


@app.get(P + "/organizer/reports")
async def reports(user=Depends(organizer), db=Depends(database, scope="function")):
    rows = (
        await db.scalars(
            select(Participation)
            .join(Task)
            .where(
                Task.organization_id == user.organization_id,
                Participation.status != "STARTED",
            )
            .order_by(Participation.created_at)
        )
    ).all()
    return page([await part_data(db, p) for p in rows], 100)


@app.get(P + "/organizer/tasks/{identifier}/participants")
async def participants(
    identifier: str, user=Depends(organizer), db=Depends(database, scope="function")
):
    task = await lock(db, Task, identifier)
    own_task(task, user)
    rows = (
        await db.scalars(select(Participation).where(Participation.task_id == identifier))
    ).all()
    return page([await part_data(db, p) for p in rows], 100)


@app.post(P + "/participations/{identifier}/reports")
async def report(
    identifier: str,
    text: str = Form(..., min_length=10, max_length=2000),
    attachments: list[UploadFile] = File(default=[]),
    idempotency_key: str = Header(...),
    user=Depends(resident),
    db=Depends(database, scope="function"),
):
    throttle(("submit", user.id))
    if len(attachments) > 3:
        fail("INVALID_FIELDS", "Не более трёх фотографий", 422)
    files = []
    for upload in attachments:
        content = await upload.read(10 * 1024 * 1024 + 1)
        if len(content) > 10 * 1024 * 1024:
            fail("INVALID_FIELDS", "Файл больше 10 МБ", 422)
        try:
            im = Image.open(io.BytesIO(content))
            if im.format not in ["JPEG", "PNG", "WEBP"]:
                raise ValueError()
            im.load()
            files.append(
                (
                    content,
                    Image.MIME[im.format],
                    hashlib.sha256(content).hexdigest(),
                    str(imagehash.phash(im)),
                )
            )
        except (
            UnidentifiedImageError,
            ValueError,
            OSError,
            Image.DecompressionBombError,
        ):
            fail("INVALID_FIELDS", "Нужна фотография JPEG, PNG или WebP", 422)
    idem = await idempotent(
        db,
        user,
        "report",
        idempotency_key,
        {"id": identifier, "text": text, "files": [f[2] for f in files]},
    )
    if idem.response:
        return idem.response
    part, task = await own_part(db, identifier, user)
    can_submit(part, task, "REPORT")
    criteria = part.snapshot.get("criteria", [])
    rules = []
    for c in criteria:
        passed = True
        if c["type"] == "TEXT_MIN_LENGTH":
            passed = len(text.strip()) >= c["min_length"]
        if c["type"] == "ATTACHMENT_COUNT":
            passed = len(files) >= c.get("min_count", 1)
        rules.append(
            {
                "rule_id": c["id"],
                "result": "PASS" if passed else "NEEDS_FIX",
                "reason": c.get("description", "Проверьте требования отчёта"),
            }
        )
    incomplete = any(r["result"] == "NEEDS_FIX" for r in rules)
    old = (await db.scalars(select(Submission).where(Submission.participation_id == part.id))).all()
    flags = []
    if await db.scalar(
        select(Submission.id)
        .where(
            func.lower(func.trim(Submission.text)) == text.strip().lower(),
            Submission.participation_id != part.id,
        )
        .limit(1)
    ):
        flags.append("Похожий текст другого отчёта")
    sub = Submission(participation_id=part.id, attempt=len(old) + 1, text=text, result={})
    db.add(sub)
    await db.flush()
    storage.mkdir(parents=True, exist_ok=True)
    existing_hashes = (await db.scalars(select(Attachment.phash))).all() if files else []
    for content, mime, sha, phash in files:
        if await db.scalar(select(Attachment.id).where(Attachment.sha256 == sha).limit(1)):
            flags.append("Точное совпадение фотографии")
        elif any(
            imagehash.hex_to_hash(phash) - imagehash.hex_to_hash(other) <= 6
            for other in existing_hashes
        ):
            flags.append("Возможно похожая фотография — проверьте вручную")
        att = Attachment(submission_id=sub.id, mime=mime, sha256=sha, phash=phash)
        db.add(att)
        await db.flush()
        (storage / att.id).write_bytes(content)
    sub.result = {
        "decision": "NEEDS_FIX" if incomplete else "REVIEW",
        "rule_results": rules,
        "risk_flags": flags,
    }
    part.status = "CHANGES_REQUESTED" if incomplete else "UNDER_REVIEW"
    part.reason = "Выполните требования отчёта" if incomplete else None
    part.version += 1
    part.submitted_at = now()
    if files and not incomplete:
        db.add(Job(submission_id=sub.id))
    audit(db, user, "SUBMIT_REPORT", part)
    idem.response = {
        "submission_id": sub.id,
        "status": part.status,
        "rules": sub.result,
    }
    return idem.response


class Answers(BaseModel):
    answers: list[dict] = Field(max_length=10)


@app.post(P + "/participations/{identifier}/survey")
async def survey(
    identifier: str,
    body: Answers,
    user=Depends(resident),
    db=Depends(database, scope="function"),
):
    throttle(("submit", user.id))
    part, task = await own_part(db, identifier, user)
    if part.status == "APPROVED":
        return await approve(db, part, user, "SURVEY")
    can_submit(part, task, "SURVEY")
    questions = part.snapshot["survey_schema"]["questions"]
    answers = {a.get("question_id"): a.get("value") for a in body.answers}
    if len(answers) != len(body.answers) or set(answers) - {q["id"] for q in questions}:
        fail("INVALID_FIELDS", "Неизвестные или повторяющиеся вопросы", 422)
    for q in questions:
        value = answers.get(q["id"])
        if value is None or value == "" or value == []:
            if q.get("required"):
                fail("INVALID_FIELDS", "Ответьте на обязательные вопросы", 422)
            continue
        choices = {o["id"] for o in q.get("options", [])}
        valid = False
        if q["type"] == "TEXT":
            valid = isinstance(value, str) and bool(value.strip()) and len(value) <= 2000
        if q["type"] == "SINGLE_CHOICE":
            valid = isinstance(value, str) and value in choices
        if q["type"] == "MULTI_CHOICE":
            valid = (
                isinstance(value, list)
                and all(isinstance(v, str) for v in value)
                and len(set(value)) == len(value)
                and set(value) <= choices
            )
        if not valid:
            fail("INVALID_FIELDS", "Проверьте ответы анкеты", 422)
    db.add(
        Submission(
            participation_id=part.id,
            attempt=1,
            answers=body.answers,
            result={"decision": "PASS", "source": "SURVEY"},
        )
    )
    part.submitted_at = now()
    return await approve(db, part, None, "SURVEY")


@app.post(P + "/organizer/reports/{identifier}/decision")
async def report_decision(
    identifier: str,
    body: Decision,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    part, _ = await own_part(db, identifier, user)
    if part.escalated:
        fail("INVALID_STATE", "Проверку выполняет модератор")
    return await decide_report(db, part, body, user)


async def decide_report(db, part, body, user):
    if part.status == "APPROVED" and body.action == "APPROVE":
        return await approve(db, part, user, "HUMAN")
    version(part, body.expected_version)
    if part.status != "UNDER_REVIEW" or body.action not in [
        "APPROVE",
        "RETURN",
        "REJECT",
    ]:
        fail("INVALID_STATE", "Отчёт уже рассмотрен")
    if body.action == "APPROVE":
        return await approve(db, part, user, "HUMAN")
    if not (body.reason or "").strip():
        fail("INVALID_FIELDS", "Укажите причину", 422)
    part.reason = body.reason
    part.status = "CHANGES_REQUESTED" if body.action == "RETURN" else "REJECTED"
    part.version += 1
    if part.status == "REJECTED":
        part.completed_at = now()
    audit(db, user, body.action + "_REPORT", part, body.reason)
    return {"status": part.status, "version": part.version}


@app.post(P + "/organizer/reports/{identifier}/escalate")
async def escalate(
    identifier: str,
    body: VersionBody,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    part, _ = await own_part(db, identifier, user)
    version(part, body.expected_version)
    if part.status != "UNDER_REVIEW" or part.escalated or not (body.reason or "").strip():
        fail("INVALID_STATE", "Для передачи нужен ожидающий проверки отчёт и причина")
    part.escalated = True
    part.reason = body.reason
    part.version += 1
    audit(db, user, "ESCALATE", part, body.reason)
    return {"exception_id": part.id}


@app.get(P + "/moderator/exceptions")
async def exceptions(user=Depends(moderator), db=Depends(database, scope="function")):
    rows = (await db.scalars(select(Participation).where(Participation.escalated.is_(True)))).all()
    return page([await part_data(db, p) for p in rows], 100)


@app.get(P + "/moderator/exceptions/{identifier}")
async def exception_detail(
    identifier: str, user=Depends(moderator), db=Depends(database, scope="function")
):
    part = await lock(db, Participation, identifier)
    if not part.escalated:
        fail("NOT_FOUND", "Исключение не найдено", 404)
    return await part_data(db, part)


@app.post(P + "/moderator/exceptions/{identifier}/resolve")
async def resolve(
    identifier: str,
    body: Decision,
    user=Depends(moderator),
    db=Depends(database, scope="function"),
):
    part = await lock(db, Participation, identifier)
    if not part.escalated:
        fail("INVALID_STATE", "Исключение уже закрыто")
    if part.assigned_to and part.assigned_to != user.id:
        fail("INVALID_STATE", "Исключение назначено другому модератору")
    part.assigned_to = user.id
    version(part, body.expected_version)
    if not (body.reason or "").strip():
        fail("INVALID_FIELDS", "Укажите обоснование решения", 422)
    if body.action == "HAND_BACK":
        part.version += 1
        result = {"status": part.status}
    else:
        result = await decide_report(db, part, body, user)
    part.escalated = False
    audit(db, user, "RESOLVE_EXCEPTION", part, body.reason)
    return result


@app.post(P + "/organizer/tasks/{identifier}/tokens")
async def issue_token(
    identifier: str,
    body: dict,
    user=Depends(organizer),
    db=Depends(database, scope="function"),
):
    part, task = await own_part(db, body.get("participation_id"), user)
    if part.task_id != identifier:
        fail("FORBIDDEN", "Неверное задание", 403)
    can_submit(part, task, "QR")
    old = (
        await db.scalars(select(Token).where(Token.participation_id == part.id).with_for_update())
    ).all()
    for token in old:
        if token.state == "ISSUED":
            token.state = "REVOKED"
    raw = secrets.token_urlsafe(24)
    token = Token(
        participation_id=part.id,
        token_hash=digest(raw),
        expires_at=min(now() + timedelta(minutes=15), date(part.snapshot["deadline_at"])),
    )
    db.add(token)
    await db.flush()
    audit(db, user, "ISSUE_TOKEN", token)
    return {"id": token.id, "token": raw, "expires_at": token.expires_at}


@app.post(P + "/organizer/tokens/{identifier}/revoke")
async def revoke_token(
    identifier: str, user=Depends(organizer), db=Depends(database, scope="function")
):
    token = await db.get(Token, identifier)
    if not token:
        fail("NOT_FOUND", "Код не найден", 404)
    await own_part(db, token.participation_id, user)
    token = await lock(db, Token, identifier)
    if token.state == "ISSUED":
        token.state = "REVOKED"
    audit(db, user, "REVOKE_TOKEN", token)
    return {"status": token.state}


@app.post(P + "/participations/{identifier}/code")
async def consume_code(
    identifier: str,
    body: dict,
    user=Depends(resident),
    db=Depends(database, scope="function"),
):
    throttle(("code", user.id), 10)
    part, task = await own_part(db, identifier, user)
    token = await db.scalar(
        select(Token)
        .where(
            Token.token_hash == digest(str(body.get("token", ""))),
            Token.participation_id == part.id,
        )
        .with_for_update()
    )
    if not token:
        fail("TOKEN_INVALID", "Код недействителен")
    if token.state == "CONSUMED" and part.status == "APPROVED":
        return await approve(db, part, None, "QR")
    can_submit(part, task, "QR")
    if token.state != "ISSUED" or token.expires_at <= now():
        fail("TOKEN_EXPIRED", "Срок кода истёк или код отозван")
    token.state = "CONSUMED"
    part.submitted_at = now()
    return await approve(db, part, None, "QR")


@app.get(P + "/attachments/{identifier}")
async def attachment(
    identifier: str, user=Depends(current), db=Depends(database, scope="function")
):
    att = await db.get(Attachment, identifier)
    if not att:
        fail("NOT_FOUND", "Файл не найден", 404)
    sub = await db.get(Submission, att.submission_id)
    part, _ = await own_part(db, sub.participation_id, user)
    if user.role == "moderator" and not part.escalated:
        fail("FORBIDDEN", "Файл недоступен", 403)
    return FileResponse(storage / att.id, media_type=att.mime)


@app.get(P + "/me/wallet", response_model=WalletResponse)
async def wallet(user=Depends(resident), db=Depends(database, scope="function")):
    row = await db.get(Wallet, user.id)
    entries = (await db.scalars(select(Ledger).where(Ledger.user_id == user.id))).all()
    return {
        "balance": row.balance,
        "earned_total": sum(e.delta for e in entries if e.delta > 0),
        "spent_total": -sum(e.delta for e in entries if e.delta < 0),
    }


@app.get(P + "/me/ledger")
async def ledger(user=Depends(resident), db=Depends(database, scope="function")):
    entries = (
        await db.scalars(
            select(Ledger).where(Ledger.user_id == user.id).order_by(Ledger.created_at.desc())
        )
    ).all()
    return page(
        [
            {"id": e.id, "delta": e.delta, "title": e.title, "created_at": e.created_at}
            for e in entries
        ],
        100,
    )


async def reward_data(db, reward, user):
    count = await db.scalar(
        select(func.count())
        .select_from(Inventory)
        .where(Inventory.reward_id == reward.id, Inventory.status == "AVAILABLE")
    )
    wallet = await db.get(Wallet, user.id)
    return {
        "id": reward.id,
        "title": reward.title,
        "description": reward.description,
        "provider_name": reward.provider_name,
        "price": reward.price,
        "available": count,
        "active": reward.active,
        "version": reward.version,
        "valid_until": reward.valid_until,
        "can_redeem": bool(
            wallet
            and wallet.balance >= reward.price
            and count
            and reward.active
            and (not reward.valid_until or reward.valid_until > now())
        ),
    }


@app.get(P + "/rewards")
@app.get(P + "/moderator/rewards")
async def rewards(
    user=Depends(roles("resident", "moderator")), db=Depends(database, scope="function")
):
    stmt = select(Reward).order_by(Reward.title, Reward.id)
    if user.role == "resident":
        stmt = stmt.where(Reward.active.is_(True))
    return page([await reward_data(db, r, user) for r in (await db.scalars(stmt)).all()], 100)


@app.get(P + "/rewards/{identifier}")
async def reward_detail(
    identifier: str, user=Depends(resident), db=Depends(database, scope="function")
):
    reward = await db.get(Reward, identifier)
    if not reward:
        fail("NOT_FOUND", "Награда не найдена", 404)
    return await reward_data(db, reward, user)


class RewardBody(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=10, max_length=3000)
    provider_name: str = Field(min_length=2, max_length=120)
    price: int = Field(gt=0, le=100000)
    active: bool = True
    expected_version: int | None = None


@app.post(P + "/moderator/rewards", status_code=201)
async def create_reward(
    body: RewardBody, user=Depends(moderator), db=Depends(database, scope="function")
):
    reward = Reward(**body.model_dump(exclude={"expected_version"}))
    db.add(reward)
    await db.flush()
    audit(db, user, "CREATE_REWARD", reward)
    return await reward_data(db, reward, user)


@app.patch(P + "/moderator/rewards/{identifier}")
async def edit_reward(
    identifier: str,
    body: RewardBody,
    user=Depends(moderator),
    db=Depends(database, scope="function"),
):
    reward = await lock(db, Reward, identifier)
    version(reward, body.expected_version)
    for key, value in body.model_dump(exclude={"expected_version"}).items():
        setattr(reward, key, value)
    reward.version += 1
    audit(db, user, "UPDATE_REWARD", reward)
    return await reward_data(db, reward, user)


class Codes(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=500)


@app.post(P + "/moderator/rewards/{identifier}/inventory")
async def add_codes(
    identifier: str,
    body: Codes,
    user=Depends(moderator),
    db=Depends(database, scope="function"),
):
    reward = await lock(db, Reward, identifier)
    added = 0
    for code in set(body.codes):
        if not 1 <= len(code.strip()) <= 200:
            fail("INVALID_FIELDS", "Проверьте длину кодов", 422)
        if not await db.scalar(select(Inventory.id).where(Inventory.code_hash == digest(code))):
            db.add(
                Inventory(
                    reward_id=identifier,
                    code_hash=digest(code),
                    code_ciphertext=cipher().encrypt(code.encode()).decode(),
                )
            )
            added += 1
    audit(db, user, "ADD_INVENTORY", reward)
    return {"added": added}


class Redeem(BaseModel):
    expected_price: int = Field(gt=0)


@app.post(P + "/rewards/{identifier}/redeem")
async def redeem(
    identifier: str,
    body: Redeem,
    idempotency_key: str = Header(...),
    user=Depends(resident),
    db=Depends(database, scope="function"),
):
    throttle(("redeem", user.id))
    idem = await idempotent(
        db,
        user,
        "redeem",
        idempotency_key,
        {"reward_id": identifier, **body.model_dump()},
    )
    if idem.response:
        issued = await db.get(Redemption, idem.response["redemption_id"])
        data = await redemption_data(db, issued)
        return {**idem.response, "code": data["code"], "replayed": True}
    wallet = await db.scalar(select(Wallet).where(Wallet.user_id == user.id).with_for_update())
    reward = await lock(db, Reward, identifier)
    if not reward.active or (reward.valid_until and reward.valid_until <= now()):
        fail("OUT_OF_STOCK", "Награда недоступна")
    if body.expected_price != reward.price:
        fail("PRICE_CHANGED", "Цена изменилась. Подтвердите новую цену")
    if wallet.balance < reward.price:
        fail("INSUFFICIENT_POINTS", "Недостаточно баллов")
    inventory = await db.scalar(
        select(Inventory)
        .where(Inventory.reward_id == identifier, Inventory.status == "AVAILABLE")
        .order_by(Inventory.id)
        .limit(1)
        .with_for_update()
    )
    if not inventory:
        fail("OUT_OF_STOCK", "Награда закончилась")
    row = Redemption(
        user_id=user.id,
        reward_id=identifier,
        inventory_id=inventory.id,
        price_snapshot=reward.price,
    )
    db.add(row)
    await db.flush()
    inventory.status = "ISSUED"
    wallet.balance -= reward.price
    db.add(
        Ledger(
            user_id=user.id,
            delta=-reward.price,
            source_type="DEBIT_REWARD",
            source_id=row.id,
            title=reward.title,
        )
    )
    audit(db, user, "REDEEM_REWARD", row)
    idem.response = {
        "redemption_id": row.id,
        "price_snapshot": reward.price,
        "balance": wallet.balance,
        "replayed": False,
    }
    # Keep the secret only in encrypted inventory; replay resolves it below.
    return {
        **idem.response,
        "code": cipher().decrypt(inventory.code_ciphertext.encode()).decode(),
    }


@app.get(P + "/me/redemptions")
async def redemptions(user=Depends(resident), db=Depends(database, scope="function")):
    rows = (
        await db.scalars(
            select(Redemption)
            .where(Redemption.user_id == user.id)
            .order_by(Redemption.created_at.desc())
        )
    ).all()
    return page([await redemption_data(db, r) for r in rows], 100)


async def redemption_data(db, row):
    reward = await db.get(Reward, row.reward_id)
    inventory = await db.get(Inventory, row.inventory_id)
    return {
        "id": row.id,
        "title": reward.title,
        "description": reward.description,
        "price_snapshot": row.price_snapshot,
        "code": cipher().decrypt(inventory.code_ciphertext.encode()).decode(),
        "issued_at": row.created_at,
        "status": "ISSUED",
    }


@app.get(P + "/me/redemptions/{identifier}")
async def redemption_detail(
    identifier: str, user=Depends(resident), db=Depends(database, scope="function")
):
    row = await db.get(Redemption, identifier)
    if not row or row.user_id != user.id:
        fail("NOT_FOUND", "Награда не найдена", 404)
    return await redemption_data(db, row)


@app.get(P + "/organizer/analytics")
@app.get(P + "/moderator/analytics")
async def analytics(
    user=Depends(roles("organizer", "moderator")),
    db=Depends(database, scope="function"),
):
    stmt = select(Participation).join(Task)
    if user.role == "organizer":
        stmt = stmt.where(Task.organization_id == user.organization_id)
    rows = (await db.scalars(stmt)).all()
    approved = [p for p in rows if p.status == "APPROVED"]
    auto = sum(p.source in ["SURVEY", "QR"] for p in approved)
    durations = sorted(
        (p.completed_at - p.submitted_at).total_seconds()
        for p in rows
        if p.completed_at and p.submitted_at
    )
    return {
        "started": len(rows),
        "submitted": sum(p.submitted_at is not None for p in rows),
        "approved": len(approved),
        "auto_approved": auto,
        "auto_percent": round(auto / len(approved) * 100, 1) if approved else None,
        "median_seconds": durations[len(durations) // 2] if durations else None,
        "p95_seconds": durations[min(len(durations) - 1, int(len(durations) * 0.95))]
        if durations
        else None,
        "credited_points": sum(p.snapshot["points"] for p in approved),
        "assumed_manual_minutes": 3,
        "estimated_hours_saved": round(auto * 3 / 60, 2),
    }


@app.get(P + "/moderator/audit")
async def audit_list(user=Depends(moderator), db=Depends(database, scope="function")):
    rows = (await db.scalars(select(Audit).order_by(Audit.created_at.desc()).limit(100))).all()
    return page(
        [
            {
                "id": a.id,
                "action": a.action,
                "object_id": a.object_id,
                "reason": a.reason,
                "created_at": a.created_at,
            }
            for a in rows
        ],
        100,
    )
