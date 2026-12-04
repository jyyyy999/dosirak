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


@pytest.mark.parametrize(
    ("index", "op", "key", "name"),
    [(17, "exists_in", "workouts", "운동 기록"), (21, "not_exists_in", "shifts", "알바 근무")],
)
def test_eval_requires_same_day_reference_to_gate_reminder(
    ev: ModuleType, index: int, op: str, key: str, name: str
) -> None:
    reference = {"op": op, "collection": key, "same_day": True}
    good = {"collection": "reminders", "where": {"rules": [reference]}}
    alternatives = [
        {"collection": key, "title_template": f"{op} {name}"},
        {"collection": "reminders", "shift_if": [{"when": good["where"], "to": "20:00"}]},
        {"collection": key, "where": good["where"]},
        {"collection": "reminders", "where": {"rules": [{**reference, "same_day": False}]}},
        {"collection": "reminders", "where": {"rules": [{**reference, "collection": "other"}]}},
        {
            "collection": "reminders",
            "where": {
                "match": "any",
                "rules": [reference, {"field": "done", "op": "=", "value": False}],
            },
        },
    ]
    for config in [good, *alternatives]:
        proposal = _proposal(
            blocks=["record_reminder"],
            steps=[{"block": "record_reminder", "config": config}],
            collections=[{"key": key, "name": name}, {"key": "other", "name": "무관한 기록"}],
        )
        outcome = ev.outcome_from_saved(_saved(index, proposal))
        assert bool(ev.check(outcome, ev.CASES[index - 1].expect)) is (config is not good)


def test_eval_allows_explaining_conditional_report_limit(ev: ModuleType) -> None:
    unsupported = ["과제 마감일에 지출 리포트 생략(예약 보고에 조건을 걸 수 없음)"]
    expect = ev.CASES[21].expect
    honest = ev.outcome_from_saved(_saved(22, _proposal(blocks=[], unsupported=unsupported)))
    unconditional = ev.outcome_from_saved(
        _saved(22, _proposal(blocks=["digest_report"], unsupported=unsupported))
    )
    assert ev.check(honest, expect) == []
    assert ev.check(unconditional, expect)


def test_eval_counts_all_ingredients_in_a_group(ev: ModuleType) -> None:
    ingredients = [{"block": block} for block in ("text_input", "llm_extract", "save_records")]
    proposal = _proposal(blocks=[])
    proposal["cards"] = [
        {"block": "text_input", "summary": "말로 기록하기", "ingredients": ingredients}
    ]
    outcome = ev.outcome_from_saved(_saved(3, proposal))
    assert outcome.blocks == ["text_input", "llm_extract", "save_records"]
    assert outcome.summaries == ["말로 기록하기"]


def test_protein_check_accepts_filtering_input_but_not_an_unrelated_condition(
    ev: ModuleType,
) -> None:
    extract = {"block": "llm_extract", "config": {"collection": "protein"}}
    condition = {
        "block": "condition",
        "config": {"rules": [{"op": "exists_in", "collection": "workouts"}]},
    }
    save = {"block": "save_records"}
    for steps in ([condition, extract, save], [extract, condition, save]):
        proposal = _proposal(
            blocks=[step["block"] for step in steps],
            steps=steps,
            collections=[
                {"key": "workouts", "name": "운동 기록"},
                {"key": "protein", "name": "단백질"},
            ],
        )
        result = ev.outcome_from_saved(_saved(17, proposal))
        assert bool(ev.check(result, ev.CASES[16].expect)) is (steps[0] is condition)
