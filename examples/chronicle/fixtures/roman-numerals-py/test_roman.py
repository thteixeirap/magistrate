from roman import to_roman


def test_to_roman() -> None:
    assert [to_roman(n) for n in (4, 9, 14, 1994)] == ["IV", "IX", "XIV", "MCMXCIV"]
