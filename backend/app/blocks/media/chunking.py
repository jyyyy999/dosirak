"""긴 받아쓰기·글을 시간 또는 글자 단위 조각으로 나누는 순수 함수(DB·네트워크 없음)."""

import re
from collections.abc import Sequence

from app.llm.stt import TranscriptSegment

from .keys import TextChunk

# 문장 경계: 마침표·물음표·느낌표(+닫는 따옴표) 뒤 공백, 또는 줄바꿈.
_SENTENCE_END = re.compile(r"(?<=[.!?。？！])\s+|(?<=[.!?。？！][\"'”’)\]])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text) if part and part.strip()]


def chunk_by_chars(text: str, size: int) -> list[TextChunk]:
    """문장 경계를 지키며 size자 이하 조각으로 나눈다. size보다 긴 문장은 잘라서 넣는다."""
    pieces: list[str] = []
    current = ""
    for sentence in split_sentences(text):
        while len(sentence) > size:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:size])
            sentence = sentence[size:]
        if current and len(current) + 1 + len(sentence) > size:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}" if current else sentence
    if current:
        pieces.append(current)
    return [TextChunk(index=i, text=piece) for i, piece in enumerate(pieces, start=1)]


def chunk_by_time(
    segments: Sequence[TranscriptSegment], window_seconds: float, duration_seconds: float
) -> list[TextChunk]:
    """구간 시작 시각이 속한 window(예: 20분)별로 묶는다. 말소리가 없는 구간은 건너뛴다.

    조각의 start·end는 window 경계(마지막 조각의 end는 녹음 길이)라 '0:20:00~0:40:00'처럼 읽힌다.
    """
    if window_seconds <= 0:
        raise ValueError("window_seconds는 0보다 커야 합니다.")
    buckets: dict[int, list[str]] = {}
    for segment in sorted(segments, key=lambda s: s.start):
        text = segment.text.strip()
        if text:
            buckets.setdefault(int(segment.start // window_seconds), []).append(text)
    end_of_audio = max(duration_seconds, max((s.end for s in segments), default=0.0))
    chunks: list[TextChunk] = []
    for number, bucket in enumerate(sorted(buckets), start=1):
        start = bucket * window_seconds
        chunks.append(
            TextChunk(
                index=number,
                text=" ".join(buckets[bucket]),
                start_seconds=start,
                end_seconds=min(start + window_seconds, end_of_audio),
            )
        )
    return chunks


def estimate_segments(text: str, duration_seconds: float) -> list[TranscriptSegment]:
    """구간 타임스탬프가 없을 때 말하는 속도가 일정하다고 보고 글자 수 비율로 시각을 추정한다."""
    sentences = split_sentences(text)
    total = sum(len(s) for s in sentences)
    if not total or duration_seconds <= 0:
        return []
    segments: list[TranscriptSegment] = []
    seen = 0
    for sentence in sentences:
        start = duration_seconds * seen / total
        seen += len(sentence)
        segments.append(
            TranscriptSegment(start=start, end=duration_seconds * seen / total, text=sentence)
        )
    return segments


def refine_segments(
    segments: Sequence[TranscriptSegment], window_seconds: float
) -> list[TranscriptSegment]:
    """window보다 긴 구간(구간 정보 없는 모델·조각 단위 결과)을 문장별 추정 구간으로 쪼갠다."""
    refined: list[TranscriptSegment] = []
    for segment in segments:
        length = segment.end - segment.start
        if length <= window_seconds:
            refined.append(segment)
            continue
        for part in estimate_segments(segment.text, length):
            refined.append(
                TranscriptSegment(
                    start=segment.start + part.start, end=segment.start + part.end, text=part.text
                )
            )
    return refined
