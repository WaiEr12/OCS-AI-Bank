from dataclasses import dataclass


@dataclass
class AiAnswer:
    answer: str
    answer_items: list[str]
    analysis: str
    confidence: float
    provider: str
    model: str
    ai_detected_subject: str = ""
    subject_confidence: float = 0.0


@dataclass
class AnswerResult:
    ok: bool
    question: str = ""
    answer: str = ""
    analysis: str = ""
    confidence: float = 0
    source: str = ""
    error: str = ""
