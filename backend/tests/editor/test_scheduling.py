"""W1 reschedule_agent 어댑터: 실제 함수 연결, async 허용, 실패는 삼키고 로그."""

import logging

import pytest

import app.engine
from app.editor import scheduling

# conftest의 autouse 픽스처가 바꾸기 전의 실제 함수
real_resolver = scheduling._engine_reschedule


def test_adapter_resolves_w1_reschedule_agent() -> None:
    assert real_resolver() is app.engine.reschedule_agent


async def test_adapter_awaits_async_and_swallows_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    called: list[int] = []

    async def async_reschedule(agent_id: int) -> None:
        called.append(agent_id)

    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: async_reschedule)
    await scheduling.reschedule_agent(3)
    assert called == [3]

    def broken(agent_id: int) -> None:
        raise RuntimeError("scheduler down")

    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: broken)
    with caplog.at_level(logging.ERROR, logger="app.editor.scheduling"):
        await scheduling.reschedule_agent(4)  # 예외를 올리지 않는다.
    assert "agent_id=4" in caplog.text

    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: None)
    await scheduling.reschedule_agent(5)
