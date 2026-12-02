"""테스트용 짧은 오디오(사인파)를 메모리에서 만든다. 실제 녹음 파일을 리포에 넣지 않는다."""

import math
import struct
from io import BytesIO
from typing import Literal

import av

RATE = 8000

_CODEC = {"m4a": ("mp4", "aac"), "mp3": ("mp3", "libmp3lame"), "wav": ("wav", "pcm_s16le")}


def _pcm(seconds: float, rate: int) -> bytes:
    count = int(seconds * rate)
    return b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(count)
    )


def make_tone(fmt: Literal["m4a", "mp3", "wav"], seconds: float, rate: int = RATE) -> bytes:
    """seconds 길이의 440Hz 사인파를 fmt 형식 파일 바이트로."""
    container_format, codec = _CODEC[fmt]
    buffer = BytesIO()
    with av.open(buffer, mode="w", format=container_format) as out:
        stream = out.add_stream(codec, rate=rate, layout="mono")
        pcm = _pcm(seconds, rate)
        chunk = rate  # 1초씩
        resampler = av.AudioResampler(
            format=stream.codec_context.format.name, layout="mono", rate=rate
        )
        pts = 0
        for offset in range(0, len(pcm) // 2, chunk):
            samples = min(chunk, len(pcm) // 2 - offset)
            frame = av.AudioFrame(format="s16", layout="mono", samples=samples)
            frame.sample_rate = rate
            frame.planes[0].update(pcm[offset * 2 : (offset + samples) * 2])
            for converted in resampler.resample(frame):
                converted.pts = pts
                pts += converted.samples
                for packet in stream.encode(converted):
                    out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return buffer.getvalue()


def make_silence(fmt: Literal["m4a", "wav"], seconds: float, rate: int = RATE) -> bytes:
    """긴 무음 파일(빠르게 만들 수 있어 분할 테스트에 쓴다)."""
    container_format, codec = _CODEC[fmt]
    buffer = BytesIO()
    with av.open(buffer, mode="w", format=container_format) as out:
        stream = out.add_stream(codec, rate=rate, layout="mono")
        resampler = av.AudioResampler(
            format=stream.codec_context.format.name, layout="mono", rate=rate
        )
        total = int(seconds * rate)
        block = rate * 60  # 1분씩
        pts = 0
        for offset in range(0, total, block):
            samples = min(block, total - offset)
            frame = av.AudioFrame(format="s16", layout="mono", samples=samples)
            frame.sample_rate = rate
            frame.planes[0].update(bytes(samples * 2))
            for converted in resampler.resample(frame):
                converted.pts = pts
                pts += converted.samples
                for packet in stream.encode(converted):
                    out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return buffer.getvalue()
