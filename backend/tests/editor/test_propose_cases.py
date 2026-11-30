"""한국어 요청 픽스처: propose → diff 요약·unsupported·FeatureRequest → confirm(새 버전)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.editor.jsonpatch import get_value
from app.editor.prompt import escape_user_text
from app.editor.proposals import ProposalStore
from app.editor.schemas import LLMEditResponse
from app.models import FeatureRequest
from tests.editor.cases import CASES, EditCase
from tests.editor.helpers import FakeLLM, create_agent


def test_has_at_least_twelve_korean_cases() -> None:
    assert len(CASES) >= 12
    assert len({case.id for case in CASES}) == len(CASES)
    assert any(case.unsupported and not case.summary for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_propose_and_confirm_case(
    client: TestClient,
    auth_headers: dict[str, str],
    db: Session,
    fake_llm: FakeLLM,
    store: ProposalStore,
    rescheduled: list[int],
    case: EditCase,
) -> None:
    agent = create_agent(client, auth_headers, case.template)
    fake_llm.queue(case.response)

    response = client.post(
        f"/agents/{agent['id']}/edit/propose", json={"message": case.message}, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()

    # LLM에는 사용자 메시지가 태그 안 데이터로 들어가고, 편집기 스키마·smart 등급으로 호출된다.
    call = fake_llm.calls[0]
    assert call["block"] == "editor"
    assert call["model_tier"] == "smart"
    assert call["response_schema"] is LLMEditResponse
    assert call["ctx"].agent_id == agent["id"]
    user_content = call["messages"][-1]["content"]
    assert f"<user_request>\n{escape_user_text(case.message)}\n</user_request>" == user_content

    assert body["diff_summary"] == case.summary
    assert body["unsupported"] == case.unsupported
    assert body["base_version"] == 1
    assert body["base_version_id"] == agent["current_version_id"]
    for pointer, expected in case.checks:
        assert get_value(body["new_config"], pointer) == expected

    # 지원 블록이 없는 요청은 FeatureRequest로 남는다.
    requests = db.scalars(
        select(FeatureRequest).where(FeatureRequest.agent_id == agent["id"])
    ).all()
    assert [r.message.split("\n")[0] for r in requests] == case.unsupported
    assert all(f"원문 요청: {case.message}" in r.message for r in requests)

    if not case.summary:
        # 바뀌는 것이 없으면 확정할 수정안이 없다.
        assert body["proposal_id"] is None
        assert body["expires_at"] is None
        assert len(store) == 0
        return

    assert body["proposal_id"]
    assert body["expires_at"] is not None
    confirmed = client.post(
        f"/agents/{agent['id']}/edit/confirm",
        json={"proposal_id": body["proposal_id"]},
        headers=auth_headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    version = confirmed.json()
    assert version["version"] == 2
    assert version["config"] == body["new_config"]
    assert version["change_summary"] == "\n".join(case.summary)
    assert rescheduled == [agent["id"], agent["id"]]  # 생성 1번, 확정 1번

    versions = client.get(f"/agents/{agent['id']}/versions", headers=auth_headers).json()
    assert [v["version"] for v in versions] == [2, 1]
