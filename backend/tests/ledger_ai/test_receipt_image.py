import io

import pytest
from PIL import Image
from pillow_heif import register_heif_opener

from app.blocks.ledger_ai.receipt_image import (
    InvalidReceiptImage,
    prepare_receipt_image,
    sniff_format,
)

register_heif_opener()


def encode(image: Image.Image, fmt: str, **kwargs: object) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


def decode(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_large_jpeg_is_resized_to_1600_long_side() -> None:
    prepared = prepare_receipt_image(encode(Image.new("RGB", (4000, 3000), "white"), "JPEG"))
    assert (prepared.width, prepared.height) == (1600, 1200)
    result = decode(prepared.data)
    assert result.format == "JPEG"
    assert result.size == (1600, 1200)
    assert prepared.media_type == "image/jpeg"
    assert prepared.original_format == "jpeg"


def test_tall_receipt_keeps_aspect_ratio() -> None:
    prepared = prepare_receipt_image(encode(Image.new("RGB", (800, 3200), "white"), "JPEG"))
    assert (prepared.width, prepared.height) == (400, 1600)


def test_small_image_is_not_upscaled() -> None:
    prepared = prepare_receipt_image(encode(Image.new("RGB", (300, 500), "white"), "JPEG"))
    assert (prepared.width, prepared.height) == (300, 500)


def test_png_with_alpha_becomes_jpeg_on_white_background() -> None:
    source = Image.new("RGBA", (100, 100), (0, 0, 0, 0))  # 완전 투명
    prepared = prepare_receipt_image(encode(source, "PNG"))
    result = decode(prepared.data)
    assert result.format == "JPEG"
    assert prepared.original_format == "png"
    assert result.convert("RGB").getpixel((50, 50)) == (255, 255, 255)


def test_heic_is_converted_to_jpeg() -> None:
    data = encode(Image.new("RGB", (2400, 1800), "white"), "HEIF")
    assert sniff_format(data) == "heic"
    prepared = prepare_receipt_image(data)
    assert prepared.original_format == "heic"
    assert decode(prepared.data).format == "JPEG"
    assert (prepared.width, prepared.height) == (1600, 1200)


def test_exif_orientation_is_applied() -> None:
    source = Image.new("RGB", (200, 100), "white")
    exif = Image.Exif()
    exif[0x0112] = 6  # 시계 방향 90도 회전해서 봐야 하는 사진
    prepared = prepare_receipt_image(encode(source, "JPEG", exif=exif))
    assert (prepared.width, prepared.height) == (100, 200)


def test_base64_is_ascii_of_jpeg() -> None:
    prepared = prepare_receipt_image(encode(Image.new("RGB", (10, 10)), "JPEG"))
    assert prepared.to_base64().startswith("/9j/")  # JPEG(FFD8FF)의 base64 접두사


def test_rejects_over_size_limit() -> None:
    with pytest.raises(InvalidReceiptImage, match="10MB"):
        prepare_receipt_image(b"\xff\xd8\xff" + b"0" * (10 * 1024 * 1024))


def test_accepts_exactly_at_size_limit() -> None:
    data = encode(Image.new("RGB", (10, 10)), "JPEG")
    padded = data + b"\x00" * (10 * 1024 * 1024 - len(data))
    assert len(padded) == 10 * 1024 * 1024
    assert prepare_receipt_image(padded).width == 10


@pytest.mark.parametrize(
    "content",
    [b"", b"%PDF-1.7 ...", b"GIF89a....", b"plain text"],
    ids=["empty", "pdf", "gif", "text"],
)
def test_rejects_unsupported_format(content: bytes) -> None:
    with pytest.raises(InvalidReceiptImage):
        prepare_receipt_image(content)


def test_gif_is_rejected_even_if_it_is_a_real_image() -> None:
    with pytest.raises(InvalidReceiptImage, match="JPEG, PNG, HEIC"):
        prepare_receipt_image(encode(Image.new("RGB", (10, 10)), "GIF"))


def test_rejects_corrupt_image_with_valid_header() -> None:
    with pytest.raises(InvalidReceiptImage, match="열 수 없어요"):
        prepare_receipt_image(b"\xff\xd8\xff\xe0" + b"garbage" * 20)


def test_rejects_huge_pixel_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.blocks.ledger_ai.receipt_image.MAX_PIXELS", 1000)
    with pytest.raises(InvalidReceiptImage, match="해상도"):
        prepare_receipt_image(encode(Image.new("RGB", (100, 100)), "JPEG"))
