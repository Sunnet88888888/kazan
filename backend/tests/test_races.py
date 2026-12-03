import asyncio
from uuid import uuid4

import pytest
from test_flow import client, new_task, start


@pytest.mark.asyncio
async def test_two_residents_compete_for_last_coupon():
    org, mod, first, second = await asyncio.gather(
        client("organizer1"),
        client("moderator1"),
        client("resident1"),
        client("resident2"),
    )
    try:
        task = await new_task(org, mod, "SURVEY", 25)
        for user in [first, second]:
            part = await start(user, task)
            response = await user.post(
                f"/participations/{part}/survey",
                json={"answers": [{"question_id": "q1", "value": "a"}]},
            )
            assert response.status_code == 200
        reward = (
            await mod.post(
                "/moderator/rewards",
                json={
                    "title": "Последний купон",
                    "description": "Проверка конкурентной выдачи одного купона",
                    "provider_name": "Демо",
                    "price": 25,
                },
            )
        ).json()["id"]
        await mod.post(
            f"/moderator/rewards/{reward}/inventory",
            json={"codes": ["DEMO-" + str(uuid4())]},
        )
        before = [(await u.get("/me/wallet")).json()["balance"] for u in [first, second]]
        results = await asyncio.gather(
            *[
                u.post(
                    f"/rewards/{reward}/redeem",
                    json={"expected_price": 25},
                    headers={"Idempotency-Key": str(uuid4())},
                )
                for u in [first, second]
            ]
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        after = [(await u.get("/me/wallet")).json()["balance"] for u in [first, second]]
        assert sum(before) - sum(after) == 25
        assert all(balance >= 0 for balance in after)
    finally:
        await asyncio.gather(*(c.aclose() for c in [org, mod, first, second]))
