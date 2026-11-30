"""블록 구현 모음.

블록 모듈을 이 패키지 아래(하위 패키지 포함)에 두면 load_blocks()가 import해서
@register_block이 실행되도록 한다. 공용 파일을 고치지 않고 블록을 추가할 수 있다.

담당: ledger_input/(W3), ledger_ai/(W4), ledger_report/(W5), schedule/(W6).
"""

import importlib
import pkgutil


def load_blocks() -> None:
    """app.blocks 아래 모든 모듈을 import한다. 여러 번 불러도 안전하다."""
    for module in pkgutil.walk_packages(__path__, prefix=f"{__name__}."):
        importlib.import_module(module.name)
