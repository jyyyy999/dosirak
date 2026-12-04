"""LLM 호출 계약. 모든 LLM 호출은 `call_llm()`을 거친다(SDK 직접 호출 금지).

구현(프로바이더 선택, 재시도, 사용량·비용 기록)은 W2 담당. W0은 시그니처만 확정한다.

W2 구현 시 지켜야 할 것
- 호출마다 LLMUsage 한 행을 남긴다(user_id, agent_id, block, model, 토큰, cost_krw 정수).
  input_tokens는 전체 입력이고, 그중 캐시 쓰기·읽기 토큰은 따로 기록해 단가를 다르게 매긴다.
- 프로바이더 장애·타임아웃·키 없음은 모두 LLMUnavailable로 바꿔 던진다.
  블록은 LLMUnavailable을 잡아 규칙 기반으로 대체하거나 pending으로 돌린다.
- response_schema가 있으면 응답을 그 모델로 검증해서 인스턴스를 돌려준다.
  검증 실패도 재시도 후 LLMUnavailable로 던진다.
"""

from typing import Literal, NotRequired, Protocol, TypedDict, overload

from pydantic import BaseModel
from sqlalchemy.orm import Session

# small: 분류·파싱 같은 싼 작업 / vision: 영수증 사진 / smart: 설정 편집기, 리포트 문장
ModelTier = Literal["small", "vision", "smart"]


class TextPart(TypedDict):
    type: Literal["text"]
    text: str


class ImagePart(TypedDict):
    type: Literal["image"]
    media_type: str  # image/jpeg, image/png, ...
    data: str  # base64 (data: 접두사 없이)


class LLMMessage(TypedDict):
    """프로바이더 중립 메시지 형식. W2가 각 SDK 형식으로 변환한다."""

    role: Literal["system", "user", "assistant"]
    content: str | list[TextPart | ImagePart]
    name: NotRequired[str]
    # 캐시 지시. content(문자열)의 앞에서부터 이 글자 수까지는 요청마다 똑같은 고정 부분이라
    # 프로바이더 프롬프트 캐시에 올려도 된다는 뜻이다. 없거나 0이면 캐시하지 않는다.
    # Anthropic은 이 경계에 cache_control을 둔다. OpenAI는 접두사를 자동 캐시하므로 무시한다.
    cache_prefix: NotRequired[int]


class LLMContext(Protocol):
    """call_llm이 사용량 기록에 필요로 하는 최소 정보. RunContext가 이 형태를 만족한다.

    편집기처럼 실행(run) 밖에서 부를 때도 이 세 속성만 있으면 된다.
    """

    @property
    def user_id(self) -> int: ...

    @property
    def agent_id(self) -> int | None: ...

    @property
    def db(self) -> Session: ...


class LLMUnavailable(Exception):
    """LLM을 쓸 수 없음(키 없음, 장애, 타임아웃, 응답 형식 오류 재시도 실패 등)."""


@overload
async def call_llm(
    ctx: LLMContext,
    block: str,
    messages: list[LLMMessage],
    model_tier: ModelTier,
    response_schema: None = None,
) -> str: ...


@overload
async def call_llm[T: BaseModel](
    ctx: LLMContext,
    block: str,
    messages: list[LLMMessage],
    model_tier: ModelTier,
    response_schema: type[T],
) -> T: ...


async def call_llm(
    ctx: LLMContext,
    block: str,
    messages: list[LLMMessage],
    model_tier: ModelTier,
    response_schema: type[BaseModel] | None = None,
) -> str | BaseModel:
    """LLM을 호출한다.

    Args:
        ctx: 사용자·에이전트·DB 세션(사용량 기록용).
        block: 호출한 블록 이름(편집기는 "editor"). LLMUsage.block에 기록된다.
        messages: 프로바이더 중립 메시지 목록.
        model_tier: 모델 등급. 실제 모델 이름은 W2 설정이 정한다.
        response_schema: 주면 구조화 출력으로 받아 이 모델 인스턴스를 돌려준다.

    Returns:
        response_schema가 없으면 응답 텍스트(str), 있으면 그 모델 인스턴스.

    Raises:
        LLMUnavailable: LLM을 쓸 수 없을 때.
    """
    # 구현은 app/llm/service.py. 이 모듈의 타입을 쓰므로 순환 import를 피하려고 여기서 불러온다.
    from app.llm.service import call_llm_impl

    return await call_llm_impl(ctx, block, messages, model_tier, response_schema)
