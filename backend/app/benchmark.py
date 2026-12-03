"""Explicit demo workload. Archives its tasks after measuring API latency."""

import asyncio
import json
import os
import platform
import time
from datetime import timedelta
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.auth import hasher
from app.db import Organization, Participation, Session, Task, User, Wallet, now


async def main():
    if os.getenv("DEMO_MODE") != "true":
        raise RuntimeError("Benchmark requires DEMO_MODE=true")
    run = str(uuid4())[:8]
    async with Session.begin() as db:
        org = Organization(name="Нагрузочный тест " + run)
        db.add(org)
        await db.flush()
        users = []
        hashed = hasher.hash(os.environ["DEMO_PASSWORD"])
        for i in range(10):
            user = User(
                login=f"bench-{run}-{i}",
                display_name="Нагрузочный тест",
                role="resident",
                password_hash=hashed,
            )
            db.add(user)
            await db.flush()
            db.add(Wallet(user_id=user.id))
            users.append(user)
        tasks = []
        for i in range(100):
            snapshot = {
                "title": f"Нагрузочное задание {run} {i}",
                "description": "Демонстрационный набор для измерения производительности",
                "conditions": "Демонстрационный набор для измерения производительности",
                "points": 1,
                "category": "OTHER",
                "location_type": "ONLINE",
                "verification_mode": "SURVEY",
                "start_at": (now() - timedelta(days=1)).isoformat(),
                "deadline_at": (now() + timedelta(days=1)).isoformat(),
                "criteria": [],
                "survey_schema": {"questions": []},
            }
            task = Task(
                organization_id=org.id,
                status="PUBLISHED",
                data=snapshot,
                published=snapshot,
            )
            db.add(task)
            await db.flush()
            tasks.append(task)
            for user in users:
                db.add(Participation(user_id=user.id, task_id=task.id, snapshot=snapshot))
        org_id = org.id
    readings, writes, failures = [], [], []

    async def measure(user):
        async with httpx.AsyncClient(base_url="http://backend:8000/api/v1", timeout=30) as client:
            auth = await client.post(
                "/auth/login",
                json={"login": user.login, "password": os.environ["DEMO_PASSWORD"]},
            )
            auth.raise_for_status()
            client.headers["Authorization"] = "Bearer " + auth.json()["access_token"]
            for _ in range(10):
                started = time.monotonic()
                response = await client.get("/tasks?limit=20")
                readings.append((time.monotonic() - started) * 1000)
                if response.status_code != 200:
                    failures.append(response.status_code)
                started = time.monotonic()
                response = await client.post(f"/tasks/{tasks[0].id}/participations")
                writes.append((time.monotonic() - started) * 1000)
                if response.status_code != 200:
                    failures.append(response.status_code)

    try:
        await asyncio.gather(*(measure(u) for u in users))

        def p95(values):
            return round(sorted(values)[int(len(values) * 0.95) - 1], 2)

        print(
            json.dumps(
                {
                    "environment": platform.platform(),
                    "tasks": 100,
                    "participations": 1000,
                    "concurrent_clients": 10,
                    "read_requests": len(readings),
                    "mutation_requests": len(writes),
                    "read_p95_ms": p95(readings),
                    "mutation_p95_ms": p95(writes),
                    "mutation": "idempotent participation start",
                    "errors": failures,
                },
                ensure_ascii=False,
            )
        )
    finally:
        async with Session.begin() as db:
            for task in (
                await db.scalars(select(Task).where(Task.organization_id == org_id))
            ).all():
                task.status = "ARCHIVED"


if __name__ == "__main__":
    asyncio.run(main())
