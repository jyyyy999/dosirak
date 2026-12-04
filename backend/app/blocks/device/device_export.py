"""device_export: 컬렉션 기록을 폰 캘린더·미리알림으로 내보내는 매핑(설정 전용 출력 블록).

서버는 기기 캘린더에 접근할 수 없으므로 이 블록은 실행 때 아무것도 하지 않는다.
매핑을 AgentConfig.outputs에 두는 이유는 (1) 버전·롤백·diff 미리보기를 그대로 쓰고
(2) "말로 바꾸기"로도 매핑을 고칠 수 있게 하기 위해서다. 폰이 현재 설정을 읽어 동기화한다.

컬렉션 하나에 출력 항목 하나를 둔다. 필드가 컬렉션에 실제로 있는지·타입이 맞는지는
폰이 동기화할 때 확인하고, 맞지 않으면 그 매핑만 건너뛰고 화면에 이유를 보여준다.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.engine.block import Block, RunContext, register_block

_FIELD_KEY = r"^[a-z][a-z0-9_]{0,49}$"


class DeviceExportConfig(BaseModel):
    """기기 내보내기"""

    model_config = ConfigDict(extra="forbid")

    collection: str = Field(
        title="내보낼 기록",
        pattern=_FIELD_KEY,
        description="컬렉션. 내보낼 컬렉션 key(이 에이전트의 collections 중 하나)",
    )
    target: Literal["calendar", "reminders"] = Field(
        title="내보낼 곳",
        default="calendar",
        description=(
            "내보낼 곳. calendar=폰 캘린더의 'dosirak' 캘린더 일정, "
            "reminders=iOS 미리알림(안드로이드는 지원하지 않아 건너뜀)"
        ),
    )
    title_field: str = Field(
        title="제목 항목",
        pattern=_FIELD_KEY,
        description="제목 필드. 일정·미리알림 제목으로 쓸 필드 key",
    )
    start_field: str = Field(
        title="시작 항목",
        pattern=_FIELD_KEY,
        description="시작 필드. 시작 시각(미리알림은 마감)으로 쓸 필드 key. date·datetime",
    )
    end_field: str | None = Field(
        title="종료 항목",
        default=None,
        pattern=_FIELD_KEY,
        description="종료 필드. 종료 시각 필드 key(date·datetime). 없으면 1시간 일정(날짜면 종일)",
    )
    done_field: str | None = Field(
        title="완료 항목",
        default=None,
        pattern=_FIELD_KEY,
        description="완료 필드. 완료 여부 필드 key(bool). 폰에서 완료한 미리알림을 이 필드에 반영",
    )
    notes_field: str | None = Field(
        title="메모 항목",
        default=None,
        pattern=_FIELD_KEY,
        description="메모 필드. 일정·미리알림 메모로 붙일 필드 key",
    )


@register_block
class DeviceExportBlock(Block[DeviceExportConfig]):
    name = "device_export"
    description = (
        "컬렉션 기록을 사용자의 폰 캘린더('dosirak' 캘린더)나 iOS 미리알림으로 내보내는 매핑을 "
        "저장하는 출력 블록. 서버에서는 아무것도 하지 않고 앱이 설정을 읽어 양방향 동기화한다"
        "(기록 → 기기 항목 생성·수정·삭제, 폰에서 완료한 미리알림 → done_field). "
        "컬렉션마다 outputs에 하나씩 둔다. trigger는 쓰지 않는다."
    )
    config_schema = DeviceExportConfig
    input_keys = ()
    output_keys = ()

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: DeviceExportConfig
    ) -> dict[str, Any]:
        return {}
