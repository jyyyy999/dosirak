from typing import NoReturn

from fastapi import HTTPException, status

NOT_IMPLEMENTED_RESPONSE = {501: {"description": "아직 구현되지 않음"}}


def not_implemented(owner: str) -> NoReturn:
    """W0 골격용. 요청/응답 스키마는 확정, 본문은 담당 워커가 구현한다."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"아직 구현되지 않았습니다({owner}).",
    )
