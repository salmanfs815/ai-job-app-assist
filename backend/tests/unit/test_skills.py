import pytest

from app.domain.skills import extract_skills


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python, Go and TypeScript/React on AWS.", {"Python", "Go", "TypeScript", "React", "AWS"}),
        ("C++, C#, ASP.NET, .NET 8 and Node.js.", {"C++", "C#", ".NET", "Node.js"}),
        ("Own CI/CD, event-driven services and REST APIs", {"CI/CD", "Event-driven architecture", "REST APIs"}),
        ("Postgres (or PostgreSQL), k8s, SQL Server", {"PostgreSQL", "Kubernetes", "SQL", "SQL Server"}),
        ("We use Java.", {"Java"}),
        # Whole words only, and everyday words are not skills.
        ("JavaScript", {"JavaScript"}),
        ("Go above and beyond. Go-to-market. We react fast, rest well and trust each other.", set()),
        ("Internship for Spring 2027; swift delivery", set()),
        ("", set()),
    ],
)
def test_skills_are_found_as_whole_words(text: str, expected: set[str]) -> None:
    assert extract_skills(text) == expected
