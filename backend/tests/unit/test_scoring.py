import pytest

from app.domain.scoring import ScoreParseError, mock_score, parse_score


def test_parse_score_accepts_fenced_json_and_clamps() -> None:
    parsed = parse_score(
        '```json\n{"score": 140, "rationale": " Strong fit. ", "strengths": ["Python"], "gaps": "none"}\n```'
    )
    assert parsed.score == 100
    assert parsed.rationale == "Strong fit."
    assert parsed.strengths == ("Python",)
    assert parsed.gaps == ()


@pytest.mark.parametrize(
    "text",
    ["not json", "[1, 2]", '{"rationale": "x"}', '{"score": "high", "rationale": "x"}', '{"score": 50}'],
)
def test_parse_score_rejects_unusable_output(text: str) -> None:
    with pytest.raises(ScoreParseError):
        parse_score(text)


def test_mock_score_is_deterministic_and_rewards_overlap() -> None:
    job = "Python FastAPI PostgreSQL AWS Python FastAPI services reliability"
    strong = mock_score("Python FastAPI PostgreSQL AWS services reliability engineer", job)
    weak = mock_score("Pastry chef specializing in croissants and sourdough bread", job)
    assert strong == mock_score("Python FastAPI PostgreSQL AWS services reliability engineer", job)
    assert strong.score > weak.score
    assert strong.strengths
