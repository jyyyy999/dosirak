from collections.abc import Iterator
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time
from freezegun.api import FrozenDateTimeFactory

SEOUL = ZoneInfo("Asia/Seoul")
TEST_CLOCKS = ("00:30", "07:59", "08:01", "23:59")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--kst-time",
        default="07:59",
        choices=TEST_CLOCKS,
        help="테스트 시작 시각 (2026-12-07, Asia/Seoul)",
    )


@pytest.fixture(scope="session")
def kst_start(pytestconfig: pytest.Config) -> datetime:
    clock = time.fromisoformat(pytestconfig.getoption("--kst-time"))
    return datetime(2026, 12, 7, clock.hour, clock.minute, tzinfo=SEOUL)


@pytest.fixture(scope="session")
def test_freezer(kst_start: datetime) -> Iterator[FrozenDateTimeFactory]:
    with freeze_time(kst_start, real_asyncio=True) as freezer:
        yield freezer


@pytest.fixture(autouse=True)
def frozen_clock(
    test_freezer: FrozenDateTimeFactory, kst_start: datetime
) -> Iterator[FrozenDateTimeFactory]:
    yield test_freezer
    test_freezer.move_to(kst_start)
