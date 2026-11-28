from dataclasses import dataclass


@dataclass(frozen=True)
class Transcript:
    """Result of speech-to-text. ``engine`` records which backend ran so
    failures can be debugged later (e.g. 'groq:whisper-large-v3')."""

    text: str
    language: str | None
    duration_s: float
    engine: str
    confidence: float | None = None
