"""STT용 오디오 검사·분할. PyAV(FFmpeg 바인딩)로 길이를 읽고, 큰 파일은 조각으로 다시 인코딩한다.

- 지원 형식: m4a(AAC/MP4), mp3, wav. 형식은 클라이언트가 보낸 MIME이 아니라 파일 앞부분으로 본다.
- STT 프로바이더의 업로드 한도(OpenAI 25MB)를 넘으면 모노 16kHz AAC(m4a) 조각으로 나눈다.
  조각마다 시작 시각(초)을 함께 돌려줘서 받아쓰기 타임스탬프를 원본 기준으로 맞춘다.
- 순수 계산(형식 판별·조각 길이)은 DB·네트워크를 쓰지 않는다.
"""

import math
from dataclasses import dataclass
from fractions import Fraction
from io import BytesIO
from typing import Literal

import av
import av.error

AudioFormat = Literal["m4a", "mp3", "wav"]

MIME_BY_FORMAT: dict[AudioFormat, str] = {
    "m4a": "audio/mp4",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}

# 프로바이더 업로드 한도(OpenAI audio/transcriptions: 25MB).
PROVIDER_MAX_BYTES = 25 * 1024 * 1024
# 분할할 때 조각 하나의 길이. 48kbps 모노 AAC면 10분 ≈ 3.6MB라 한도보다 훨씬 작고,
# 조각을 여러 개 동시에 보낼 수 있어 긴 녹음도 빨리 끝난다.
PART_SECONDS = 600
PART_SAMPLE_RATE = 16_000
PART_BIT_RATE = 48_000


class AudioFormatError(ValueError):
    """지원하지 않거나 읽을 수 없는 오디오. 메시지는 사용자에게 보이는 한국어."""


@dataclass(frozen=True)
class AudioInfo:
    format: AudioFormat
    duration_seconds: float


@dataclass(frozen=True)
class AudioPart:
    """STT에 보낼 조각 하나. start_seconds는 원본에서 이 조각이 시작하는 시각."""

    index: int
    start_seconds: float
    duration_seconds: float
    filename: str
    content_type: str
    content: bytes


def sniff_audio_format(content: bytes) -> AudioFormat | None:
    """파일 앞부분으로 형식을 판별한다. 모르면 None."""
    head = content[:16]
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if len(head) >= 8 and head[4:8] == b"ftyp":
        return "m4a"
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "mp3"
    return None


def _open(content: bytes) -> av.container.InputContainer:
    try:
        return av.open(BytesIO(content), mode="r")
    except (av.error.FFmpegError, ValueError) as exc:
        raise AudioFormatError("오디오 파일을 읽을 수 없어요.") from exc


def _decoded_seconds(container: av.container.InputContainer) -> float:
    stream = container.streams.audio[0]
    samples = 0
    rate = stream.rate or 0
    for frame in container.decode(stream):
        samples += frame.samples
        rate = frame.sample_rate or rate
    return samples / rate if rate else 0.0


def probe_audio(content: bytes) -> AudioInfo:
    """형식과 길이(초). 지원하지 않거나 소리 트랙이 없으면 AudioFormatError."""
    fmt = sniff_audio_format(content)
    if fmt is None:
        raise AudioFormatError("m4a, mp3, wav 녹음만 올릴 수 있어요.")
    with _open(content) as container:
        if not container.streams.audio:
            raise AudioFormatError("소리 트랙이 없는 파일이에요.")
        stream = container.streams.audio[0]
        seconds: float | None = None
        if container.duration is not None and container.duration > 0:
            seconds = container.duration / av.time_base
        elif stream.duration is not None and stream.time_base is not None:
            seconds = float(stream.duration * stream.time_base)
        if not seconds:
            try:
                seconds = _decoded_seconds(container)
            except av.error.FFmpegError as exc:
                raise AudioFormatError("오디오 파일을 읽을 수 없어요.") from exc
    if seconds <= 0:
        raise AudioFormatError("길이가 0인 녹음이에요.")
    return AudioInfo(format=fmt, duration_seconds=seconds)


def part_count(duration_seconds: float, part_seconds: int = PART_SECONDS) -> int:
    return max(1, math.ceil(duration_seconds / part_seconds))


class _PartWriter:
    """모노 16kHz AAC(m4a) 조각 하나를 메모리에 쓴다."""

    def __init__(self, index: int, start_seconds: float) -> None:
        self.index = index
        self.start_seconds = start_seconds
        self.samples = 0
        self._buffer = BytesIO()
        self._container = av.open(self._buffer, mode="w", format="mp4")
        self._stream = self._container.add_stream("aac", rate=PART_SAMPLE_RATE, layout="mono")
        self._stream.bit_rate = PART_BIT_RATE

    def write(self, frame: av.AudioFrame) -> None:
        frame.pts = self.samples
        frame.time_base = Fraction(1, PART_SAMPLE_RATE)
        self.samples += frame.samples
        for packet in self._stream.encode(frame):
            self._container.mux(packet)

    def close(self) -> AudioPart:
        for packet in self._stream.encode(None):
            self._container.mux(packet)
        self._container.close()
        return AudioPart(
            index=self.index,
            start_seconds=self.start_seconds,
            duration_seconds=self.samples / PART_SAMPLE_RATE,
            filename=f"part-{self.index + 1:02d}.m4a",
            content_type=MIME_BY_FORMAT["m4a"],
            content=self._buffer.getvalue(),
        )


def _reencode_parts(content: bytes, part_seconds: int) -> list[AudioPart]:
    part_samples = part_seconds * PART_SAMPLE_RATE
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=PART_SAMPLE_RATE)
    parts: list[AudioPart] = []
    writer = _PartWriter(0, 0.0)
    with _open(content) as container:
        stream = container.streams.audio[0]
        try:
            decoded = [*container.decode(stream), None]
        except av.error.FFmpegError as exc:
            raise AudioFormatError("오디오 파일을 읽을 수 없어요.") from exc
        for source in decoded:
            for frame in resampler.resample(source):
                writer.write(frame)
                if writer.samples >= part_samples:
                    parts.append(writer.close())
                    start = parts[-1].start_seconds + parts[-1].duration_seconds
                    writer = _PartWriter(len(parts), start)
    if writer.samples or not parts:
        parts.append(writer.close())
    return parts


def split_for_upload(
    content: bytes,
    filename: str,
    *,
    max_bytes: int = PROVIDER_MAX_BYTES,
    part_seconds: int = PART_SECONDS,
) -> list[AudioPart]:
    """프로바이더 한도 이하면 원본 한 조각, 넘으면 part_seconds 길이의 m4a 조각들."""
    info = probe_audio(content)
    if len(content) <= max_bytes:
        return [
            AudioPart(
                index=0,
                start_seconds=0.0,
                duration_seconds=info.duration_seconds,
                filename=filename or f"audio.{info.format}",
                content_type=MIME_BY_FORMAT[info.format],
                content=content,
            )
        ]
    parts = _reencode_parts(content, part_seconds)
    too_big = [part.index for part in parts if len(part.content) > max_bytes]
    if too_big:  # 48kbps라 생길 수 없지만, 한도를 넘는 조각은 보내지 않는다.
        raise AudioFormatError("녹음을 나누지 못했어요.")
    return parts
