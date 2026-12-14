import pytest
from demo import DEFAULT, investigate


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (DEFAULT, ["5/5", "BUG-1020", "ADR-007", "trust bundle"]),
        ("Cloud SQL too many connections under load", ["BUG-1004", "ADR-014"]),
        ("memory leak in background worker", ["BUG-1051"]),
        ("FastAPI startup dependency upgrade", ["BUG-1001"]),
        ("Zig compiler comptime generics", ["0/5", "No matching incident"]),
    ],
)
async def test_offline_join(question, expected):
    result = await investigate(question)
    assert all(term in result for term in expected)
    if "0/5" in expected:
        assert "BUG-" not in result
