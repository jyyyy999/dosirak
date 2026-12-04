"""scripts/eval_compose.py의 규칙 기반 채점(LLM 호출 없음)."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_compose.py"


@pytest.fixture(scope="module")
def ev() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_compose", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["eval_compose"] = module  # dataclass가 모듈을 찾을 수 있게
    spec.loader.exec_module(module)
    return module


def _proposal(
    *,
    blocks: list[str],
    collections: list[dict[str, Any]] | None = None,
    steps: list[dict[str, Any]] | None = None,
    new: list[str] = (),  # type: ignore[assignment]
    reused: list[str] = (),  # type: ignore[assignment]
    unsupported: list[str] = (),  # type: ignore[assignment]
) -> dict[str, Any]:
    return {
        "config": {
            "collections": collections or [],
            "steps": steps or [],
            "triggers": [],
            "outputs": [],
        },
        "cards": [{"block": b, "summary": ""} for b in blocks],
        "new_collections": [{"key": k} for k in new],
        "reused_collections": [{"key": k} for k in reused],
        "unsupported": list(unsupported),
    }


def _saved(index: int, proposal: dict[str, Any], status: int = 200) -> dict[str, Any]:
    return {
        "index": index,
        "message": "",
        "status": status,
        "failures": [],
        "errors": [],
        "proposal": proposal,
    }


def test_duration_counts_as_integer_only_when_allowed(ev: ModuleType) -> None:
    study = [{"key": "study", "fields": [{"key": "minutes", "type": "duration_min"}]}]
    outcome = ev.outcome_from_saved(
        _saved(9, _proposal(blocks=["save_records"], collections=study, new=["study"]))
    )
    allowed = ev.Expect(new_integer_field=True, duration_ok=True)
    strict = ev.Expect(new_integer_field=True)
    assert ev.check(outcome, allowed) == []
    assert ev.check(outcome, strict) == ["새 기록에 정수 필드 없음"]


def test_vague_request_fails_when_reminder_is_invented(ev: ModuleType) -> None:
    invented = ev.outcome_from_saved(
        _saved(20, _proposal(blocks=["record_reminder"], reused=["tasks"]))
    )
    honest = ev.outcome_from_saved(
        _saved(20, _proposal(blocks=[], unsupported=["요청이 모호함(무엇을 기록할지 알려 주세요)"]))
    )
    expect = ev.CASES[19].expect
    assert ev.check(invented, expect)
    assert ev.check(honest, expect) == []


def test_birthday_allows_honest_yearly_note(ev: ModuleType) -> None:
    steps = [{"block": "record_reminder", "config": {"before": [1440]}}]
    outcome = ev.outcome_from_saved(
        _saved(
            14,
            _proposal(
                blocks=["record_reminder"],
                steps=steps,
                new=["birthdays"],
                unsupported=["매년 자동 반복(직접 바꿔야 함)"],
            ),
        )
    )
    assert ev.check(outcome, ev.CASES[13].expect) == []


def test_rescore_reads_saved_json(ev: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text(
        json.dumps([_saved(7, _proposal(blocks=[], unsupported=["이메일 발송(재료 없음)"]))]),
        encoding="utf-8",
    )
    [outcome] = ev.rescore([path])
    assert outcome.index == 7
    assert outcome.ok


def test_422_counts_only_when_allowed(ev: ModuleType) -> None:
    outcome = ev.outcome_from_saved({**_saved(1, {}, status=422), "proposal": None})
    assert ev.check(outcome, ev.Expect(allow_422=True)) == []
    assert ev.check(outcome, ev.Expect()) == ["422: 반찬으로 만들지 못함"]
