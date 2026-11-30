"""영수증 사진 한 장으로 receipt_extract(→ categorize)를 실제 LLM으로 시험해 보는 개발용 스크립트.

pytest가 아니다. 테스트는 LLM을 모킹하지만 이 스크립트는 실제 LLM을 호출하므로 비용이 든다.
키는 환경변수나 .env의 ANTHROPIC_API_KEY / OPENAI_API_KEY를 쓴다(.env.example 참고).

사용법(backend/ 에서, `pip install -e ".[dev]"` 후)
    python scripts/try_receipt.py path/to/receipt.jpg
    python scripts/try_receipt.py receipt.heic --categorize --categories 식비 카페 교통 기타
    python scripts/try_receipt.py receipt.jpg --save-resized out.jpg   # LLM에 보낼 사진 확인
    python scripts/try_receipt.py receipt.jpg --image-only             # LLM 호출 없이 전처리만

임시 SQLite(메모리)를 쓰므로 개발 DB에는 아무것도 저장되지 않는다. 결과는 표준출력에만 나온다.
영수증에는 개인정보(카드 일부 번호, 상호, 구매 내역)가 있을 수 있으니 출력을 공유할 때 주의한다.
종료 코드: 0 성공, 1 이미지 오류, 2 LLM 사용 불가(키 없음·장애).
"""

import argparse
import asyncio
import json
import mimetypes
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.blocks import load_blocks
from app.blocks.ledger_ai.receipt_image import InvalidReceiptImage, prepare_receipt_image
from app.db import Base
from app.engine.block import RunContext, get_block
from app.llm import LLMUnavailable
from app.models import LLMUsage, User
from app.schemas.data import DataKey, InputFile


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="영수증 사진으로 receipt_extract를 시험한다.")
    parser.add_argument("image", type=Path, help="영수증 사진(jpeg/png/heic, 10MB 이하)")
    parser.add_argument("--categorize", action="store_true", help="추출 뒤 categorize도 실행")
    parser.add_argument(
        "--categories", nargs="+", help="categorize의 카테고리 목록(기본: 블록 기본값)"
    )
    parser.add_argument("--default-payment-method", help="결제수단을 못 읽었을 때 쓸 값")
    parser.add_argument("--save-resized", type=Path, help="LLM에 보낼 전처리 JPEG를 이 경로에 저장")
    parser.add_argument("--image-only", action="store_true", help="이미지 검증·변환만 하고 끝낸다")
    return parser.parse_args()


async def main() -> int:
    args = parse_args()
    content = args.image.read_bytes()

    try:
        prepared = prepare_receipt_image(content)
    except InvalidReceiptImage as exc:
        print(f"이미지 오류: {exc}", file=sys.stderr)
        return 1
    print(
        f"이미지: {prepared.original_format} {len(content):,}B → "
        f"JPEG {prepared.width}x{prepared.height} {len(prepared.data):,}B"
    )
    if args.save_resized:
        args.save_resized.write_bytes(prepared.data)
        print(f"전처리 이미지 저장: {args.save_resized}")
    if args.image_only:
        return 0

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    load_blocks()
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        user = User(device_token="0" * 64)
        db.add(user)
        db.flush()
        ctx = RunContext(user_id=user.id, db=db, agent_id=None, now=datetime.now(UTC))

        content_type = mimetypes.guess_type(args.image.name)[0] or "application/octet-stream"
        data: dict[str, object] = {
            DataKey.RECEIPT_IMAGE: InputFile(
                filename=args.image.name, content_type=content_type, content=content
            ),
            DataKey.TRANSACTIONS: [],
        }
        steps: list[tuple[str, dict[str, object]]] = [
            (
                "receipt_extract",
                {"default_payment_method": args.default_payment_method}
                if args.default_payment_method
                else {},
            )
        ]
        if args.categorize:
            steps.append(("categorize", {"categories": args.categories} if args.categories else {}))

        try:
            for name, config in steps:
                block = get_block(name)
                data.update(await block.run(ctx, data, block.parse_config(config)))
        except LLMUnavailable as exc:
            print(f"LLM을 쓸 수 없어요: {exc}", file=sys.stderr)
            return 2

        for candidate in data[DataKey.TRANSACTIONS]:  # type: ignore[attr-defined]
            print(json.dumps(candidate.model_dump(mode="json"), ensure_ascii=False, indent=2))
        usage = db.query(LLMUsage).all()
        for row in usage:
            print(
                f"LLM 사용량: block={row.block} model={row.model} "
                f"in={row.input_tokens} out={row.output_tokens} 비용={row.cost_krw}원"
            )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
