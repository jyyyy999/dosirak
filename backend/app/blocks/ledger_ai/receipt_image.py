"""영수증 이미지 검증·변환: 형식·크기 검사 → HEIC/PNG를 JPEG로 → 긴 변 1600px로 축소."""

import base64
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from app.config import get_settings

register_heif_opener()

MAX_LONG_SIDE = 1600
JPEG_QUALITY = 85
# 압축 폭탄 방지. 일반 스마트폰 사진(최대 약 5천만 화소)보다 넉넉하게 잡는다.
MAX_PIXELS = 100_000_000
OUTPUT_MEDIA_TYPE = "image/jpeg"

_HEIC_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs", b"mif1"}


class InvalidReceiptImage(ValueError):
    """영수증 이미지를 쓸 수 없음. 메시지는 사용자에게 보일 한국어."""


@dataclass(frozen=True)
class PreparedImage:
    media_type: str  # 항상 image/jpeg
    data: bytes
    width: int
    height: int
    original_format: str  # jpeg | png | heic | webp

    def to_base64(self) -> str:
        return base64.b64encode(self.data).decode("ascii")


def sniff_format(content: bytes) -> str | None:
    """매직 바이트로 jpeg/png/heic를 판별한다. 클라이언트가 준 content_type은 믿지 않는다."""
    if content.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp"
    if content[4:8] == b"ftyp" and content[8:12] in _HEIC_BRANDS:
        return "heic"
    return None


def _to_rgb(image: Image.Image) -> Image.Image:
    """투명 배경은 흰색으로 깔고 RGB로 맞춘다(JPEG는 알파 채널이 없다)."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def prepare_receipt_image(content: bytes) -> PreparedImage:
    """업로드된 영수증 사진을 LLM에 보낼 JPEG로 만든다. 동기·CPU 작업이다.

    Raises:
        InvalidReceiptImage: 비어 있음, 10MB 초과, jpeg/png/heic가 아님, 열 수 없는 파일.
    """
    limit = get_settings().max_upload_bytes
    if not content:
        raise InvalidReceiptImage("빈 파일이에요.")
    if len(content) > limit:
        raise InvalidReceiptImage(
            f"사진이 너무 커요. {limit // (1024 * 1024)}MB 이하만 올릴 수 있어요."
        )
    original_format = sniff_format(content)
    if original_format is None:
        raise InvalidReceiptImage("JPEG, PNG, HEIC, WebP 사진만 올릴 수 있어요.")

    try:
        with Image.open(io.BytesIO(content)) as opened:
            if opened.width * opened.height > MAX_PIXELS:
                raise InvalidReceiptImage("사진 해상도가 너무 커요.")
            image = ImageOps.exif_transpose(opened)  # 폰 사진의 회전 정보를 반영
            image = _to_rgb(image)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise InvalidReceiptImage("사진을 열 수 없어요. 다른 사진으로 시도해 주세요.") from exc

    image.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.Resampling.LANCZOS)  # 확대는 하지 않음
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=JPEG_QUALITY)
    return PreparedImage(
        media_type=OUTPUT_MEDIA_TYPE,
        data=output.getvalue(),
        width=image.width,
        height=image.height,
        original_format=original_format,
    )
