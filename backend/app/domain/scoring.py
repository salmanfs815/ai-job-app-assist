"""Alignment scoring: the shape of a score, parsing model output, and the mock score.

The real path asks the model for one JSON object (see ``prompts.build_score_messages``)
and validates it here; anything unusable raises ``ScoreParseError`` so the caller can
refund the generation instead of caching or showing a made-up number. Mock mode uses
``mock_score``, a deterministic keyword-overlap estimate, so the whole feed flow works
(and is testable) with no API key.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass

MAX_RATIONALE_CHARS = 600
MAX_POINTS = 5
MAX_POINT_CHARS = 200


class ScoreParseError(ValueError):
    """The model did not return a usable score object."""


@dataclass(frozen=True, slots=True)
class AlignmentScore:
    score: int  # 0-100
    rationale: str
    strengths: tuple[str, ...]
    gaps: tuple[str, ...]


def parse_score(text: str) -> AlignmentScore:
    """Parse and validate the model's JSON score object, tolerating code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ScoreParseError("score output was not JSON") from exc
    if not isinstance(data, dict):
        raise ScoreParseError("score output was not an object")
    raw_score = data.get("score")
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        raise ScoreParseError("score output had no numeric score")
    rationale = data.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ScoreParseError("score output had no rationale")
    return AlignmentScore(
        score=max(0, min(100, round(raw_score))),
        rationale=rationale.strip()[:MAX_RATIONALE_CHARS],
        strengths=_points(data.get("strengths")),
        gaps=_points(data.get("gaps")),
    )


def _points(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    points = [item.strip()[:MAX_POINT_CHARS] for item in value if isinstance(item, str) and item.strip()]
    return tuple(points[:MAX_POINTS])


_STOPWORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "you",
        "your",
        "are",
        "will",
        "our",
        "this",
        "that",
        "from",
        "have",
        "has",
        "who",
        "can",
        "all",
        "any",
        "per",
        "job",
        "work",
        "team",
        "role",
        "years",
        "year",
        "experience",
        "including",
        "required",
        "requirements",
        "skills",
        "ability",
        "strong",
        "excellent",
        "good",
        "great",
        "new",
        "using",
        "use",
        "used",
        "within",
        "across",
        "other",
        "more",
        "most",
        "such",
        "into",
        "about",
        "their",
        "they",
        "them",
        "then",
        "than",
        "its",
        "it's",
        "we",
        "an",
        "as",
        "at",
        "be",
        "by",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "to",
        "a",
    ]
)
_WORD = re.compile(r"[a-z][a-z0-9+#.-]{2,}")


def _terms(text: str) -> Counter[str]:
    return Counter(word.strip(".-") for word in _WORD.findall(text.lower()) if word.strip(".-") not in _STOPWORDS)


def mock_score(resume_text: str, job_description_text: str) -> AlignmentScore:
    """Deterministic demo score from keyword overlap. Same inputs, same score."""
    resume_terms = set(_terms(resume_text))
    job_terms = _terms(job_description_text)
    # The posting's most repeated terms are its best proxy for requirements.
    wanted = [term for term, _ in job_terms.most_common(40)]
    if not wanted:
        return AlignmentScore(
            score=50,
            rationale="Demo score: the posting text was too short to compare against your resume.",
            strengths=(),
            gaps=(),
        )
    matched = [term for term in wanted if term in resume_terms]
    missing = [term for term in wanted if term not in resume_terms]
    ratio = len(matched) / len(wanted)
    score = round(35 + 60 * ratio)
    return AlignmentScore(
        score=score,
        rationale=(
            f"Demo score based on keyword overlap: your resume mentions {len(matched)} of the "
            f"{len(wanted)} terms this posting repeats most. Connect an OpenAI key for a real assessment."
        ),
        strengths=tuple(f"Your resume mentions {term}." for term in matched[:3]),
        gaps=tuple(f"The posting emphasizes {term}, which your resume does not mention." for term in missing[:3]),
    )
