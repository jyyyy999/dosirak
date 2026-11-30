"""에이전트 템플릿. 파일 이름(확장자 제외)이 template_key다.

템플릿은 AgentConfig JSON이다. 새 에이전트는 템플릿을 복사해 버전 1로 저장한다.
"""

import json
from functools import cache
from importlib import resources
from typing import Any


@cache
def _load_all() -> dict[str, dict[str, Any]]:
    templates: dict[str, dict[str, Any]] = {}
    for entry in resources.files(__name__).iterdir():
        if entry.name.endswith(".json"):
            templates[entry.name.removesuffix(".json")] = json.loads(entry.read_text("utf-8"))
    return templates


def list_template_keys() -> list[str]:
    return sorted(_load_all())


def load_template(key: str) -> dict[str, Any]:
    """템플릿 AgentConfig dict 사본을 돌려준다. 없으면 KeyError."""
    templates = _load_all()
    if key not in templates:
        raise KeyError(f"없는 템플릿입니다: {key!r}")
    return json.loads(json.dumps(templates[key]))
