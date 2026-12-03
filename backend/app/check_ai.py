"""Check provider access without exposing credentials or tokens."""

import asyncio
import os

import httpx

from app.worker import authorization, tls_context


async def main():
    try:
        async with httpx.AsyncClient(verify=tls_context(), timeout=30) as client:
            headers = await authorization(client)
            response = await client.get(
                os.environ["GIGACHAT_BASE_URL"] + "/models", headers=headers
            )
            response.raise_for_status()
            print("GigaChat authentication OK. Available models:")
            print([model["id"] for model in response.json()["data"]])
    except httpx.HTTPStatusError as error:
        print("Provider rejected the request:", error.response.status_code)
        raise SystemExit(1)
    except httpx.HTTPError as error:
        print("Provider connection failed:", type(error).__name__)
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
