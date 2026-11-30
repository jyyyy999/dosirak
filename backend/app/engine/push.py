import logging
from collections.abc import Sequence

import httpx

from app.schemas.data import PushItem

logger = logging.getLogger(__name__)


async def send_push(token: str | None, items: Sequence[PushItem]) -> dict[str, int]:
    counts = {"accepted": 0, "failed": 0, "skipped": 0}
    if not items:
        return counts
    if not token:
        logger.info("Expo 푸시 토큰이 없어 %d건을 건너뜁니다.", len(items))
        counts["skipped"] = len(items)
        return counts

    async with httpx.AsyncClient(timeout=10) as client:
        for offset in range(0, len(items), 100):
            batch = [
                {
                    "to": token,
                    "title": item.title,
                    "body": item.body,
                    "data": {"deeplink": item.deeplink} if item.deeplink else {},
                }
                for item in items[offset : offset + 100]
            ]
            accepted = 0
            try:
                response = await client.post("https://exp.host/--/api/v2/push/send", json=batch)
                response.raise_for_status()
                result = response.json()
                tickets = result.get("data") if isinstance(result, dict) else None
                if isinstance(tickets, list) and len(tickets) == len(batch):
                    accepted = sum(isinstance(t, dict) and t.get("status") == "ok" for t in tickets)
            except (httpx.HTTPError, ValueError):
                logger.warning("Expo 푸시 응답을 확인할 수 없습니다.")
            counts["accepted"] += accepted
            counts["failed"] += len(batch) - accepted
    return counts
